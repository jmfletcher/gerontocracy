#!/usr/bin/env python3
"""Scrape Wikipedia leadership lists + enrich birth/sex from Wikidata.

Caches raw HTML/JSON under data/raw/wikipedia/. Writes leaders_raw.parquet.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from io import StringIO
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup, Tag

from _senate_gov_leaders import load_or_fetch_html, parse_senate_gov_html

PROJECT = Path(__file__).resolve().parents[2]
RAW = PROJECT / "data/raw/wikipedia"
SENATE_GOV_RAW = PROJECT / "data/raw/senate_gov/majority-minority-leaders.htm"
OUT_PARQUET = PROJECT / "data/intermediate/leaders_raw.parquet"
OUT_JSON = PROJECT / "outputs/03_scrape_wikipedia_leaders.json"

UA = "LongevityPaperFactory-Gerontocracy/0.1 (academic research; jason.local)"
SLEEP = 0.2

PAGES = {
    "president": "List_of_presidents_of_the_United_States",
    "vice_president": "List_of_vice_presidents_of_the_United_States",
    "house_speaker": "List_of_speakers_of_the_United_States_House_of_Representatives",
    "senate_leaders": "Party_leaders_of_the_United_States_Senate",
    "house_leaders": "Party_leaders_of_the_United_States_House_of_Representatives",
}


def log(msg: str) -> None:
    print(f"[03_scrape_wikipedia] {msg}", flush=True)


def http_get(url: str, retries: int = 5) -> bytes:
    last_exc: Exception | None = None
    for attempt in range(retries):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in (429, 503):
                wait = 2 ** attempt + 1
                log(f"  HTTP {exc.code}; sleep {wait}s")
                time.sleep(wait)
                continue
            raise
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            time.sleep(1 + attempt)
    raise RuntimeError(f"GET failed {url}: {last_exc}")


def fetch_wiki_html(title: str) -> str:
    cache = RAW / f"wiki_{title}.html"
    if cache.exists() and cache.stat().st_size > 1000:
        return cache.read_text(errors="replace")
    url = "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title)
    log(f"fetch HTML {title}")
    html = http_get(url).decode("utf-8", errors="replace")
    cache.write_text(html)
    time.sleep(SLEEP)
    return html


def clean_cell(text: str) -> str:
    text = re.sub(r"\[[^\]]*\]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def parse_date(text: str) -> date | None:
    if not text:
        return None
    text = clean_cell(text)
    patterns = [
        (r"([A-Z][a-z]+ \d{1,2}, \d{4})", "%B %d, %Y"),
        (r"([A-Z][a-z]{2} \d{1,2}, \d{4})", "%b %d, %Y"),
        (r"(\d{4}-\d{2}-\d{2})", "%Y-%m-%d"),
        (r"(\d{1,2} [A-Z][a-z]+ \d{4})", "%d %B %Y"),
    ]
    for pat, fmt in patterns:
        m = re.search(pat, text)
        if not m:
            continue
        try:
            return datetime.strptime(m.group(1), fmt).date()
        except ValueError:
            continue
    m = re.search(r"\b(1[7-9]\d{2}|20\d{2})\b", text)
    if m:
        return date(int(m.group(1)), 1, 1)
    return None


def clean_person_name(raw: str) -> tuple[str | None, date | None]:
    """Normalize leader name; pull birth year from parenthetical if present."""
    if not raw:
        return None, None
    cell = clean_cell(raw)
    # Drop trailing "1st term" / "2nd term"
    cell = re.sub(r"\s+\d+(st|nd|rd|th)\s+term\s*$", "", cell, flags=re.I)
    birth = None
    # Name (b. YYYY) or Name (YYYY–YYYY) or Name (YYYY-YYYY)
    m = re.match(r"(.+?)\s*\((?:b\.\s*)?(\d{4})(?:\s*[–—\-]\s*(?:\d{4}|present|alive)?)?\)\s*$", cell, re.I)
    if m:
        name = m.group(1).strip()
        birth = date(int(m.group(2)), 1, 1)
    else:
        # Name (State) style — no birth
        m2 = re.match(r"(.+?)\s*\([^)]*\)\s*$", cell)
        name = m2.group(1).strip() if m2 else cell
    # Strip party labels glued on
    name = re.sub(r"\s+\((D|R|W|F|DR)\)\s*$", "", name)
    name = name.strip(" ·-–—")
    bad = {"name", "portrait", "vacant", "none", "majority", "democratic", "republican", ""}
    if name.lower() in bad or len(name) < 3:
        return None, None
    # Reject pure years / congress nums
    if re.fullmatch(r"\d{1,4}(st|nd|rd|th)?", name):
        return None, None
    return name, birth


def expand_table(table: Tag) -> tuple[list[str], list[list[dict]]]:
    """Expand HTML table to a grid, honoring rowspan/colspan.

    Each cell is dict(text=, href=).
    """
    # First pass: determine width from first row
    rows_raw = table.find_all("tr")
    if not rows_raw:
        return [], []
    grid: list[list[dict | None]] = []
    span_track: dict[int, tuple[int, dict]] = {}  # col -> (rows_left, cell)

    def cell_info(td: Tag) -> dict:
        def _norm_href(h: str) -> str | None:
            if h.startswith("https://en.wikipedia.org/wiki/"):
                h = "/wiki/" + h.split("/wiki/", 1)[1]
            if h.startswith("/wiki/"):
                return h
            return None

        href = None
        for link in td.find_all("a", href=True):
            h = _norm_href(link["href"])
            if not h:
                continue
            if any(
                x in h
                for x in (
                    "United_States_Congress",
                    "United_States_presidential_election",
                    "Democratic_Party",
                    "Republican_Party",
                    "File:",
                    "Party_leaders",
                    "Presidency_of_",
                )
            ):
                continue
            href = h
            break

        def _int_attr(val, default: int = 1) -> int:
            digits = re.sub(r"[^\d]", "", str(val if val is not None else default))
            return int(digits) if digits else default

        return {
            "text": clean_cell(td.get_text(" ", strip=True)),
            "href": href,
            "rowspan": _int_attr(td.get("rowspan", 1)),
            "colspan": _int_attr(td.get("colspan", 1)),
        }

    for tr in rows_raw:
        row: list[dict | None] = []
        col = 0
        tds = tr.find_all(["td", "th"], recursive=False)
        td_i = 0
        # continue until we've placed all tds and pending spans for this row width
        while td_i < len(tds) or any(c >= col and span_track.get(c, (0, None))[0] > 0 for c in list(span_track)):
            if col in span_track and span_track[col][0] > 0:
                cell, = (span_track[col][1],)
                left = span_track[col][0] - 1
                row.append(cell)
                if left > 0:
                    span_track[col] = (left, cell)
                else:
                    del span_track[col]
                col += 1
                continue
            if td_i >= len(tds):
                break
            info = cell_info(tds[td_i])
            td_i += 1
            for _ in range(info["colspan"]):
                row.append({"text": info["text"], "href": info["href"]})
                if info["rowspan"] > 1:
                    span_track[col] = (info["rowspan"] - 1, {"text": info["text"], "href": info["href"]})
                col += 1
        grid.append(row)

    # pad ragged rows
    width = max((len(r) for r in grid), default=0)
    for r in grid:
        while len(r) < width:
            r.append({"text": "", "href": None})
    headers = [c["text"] if c else "" for c in grid[0]] if grid else []
    body = [[c if c else {"text": "", "href": None} for c in r] for r in grid[1:]]
    return headers, body


def wiki_title_from_href(href: str | None) -> str | None:
    if not href or not href.startswith("/wiki/"):
        return None
    title = urllib.parse.unquote(href.split("/wiki/", 1)[1])
    if title.startswith(("File:", "Help:", "Wikipedia:", "Template:", "Category:")):
        return None
    return title.replace("_", " ")


def _expand_presidential_inaugurations(start: date, end: date | None) -> list[date]:
    """Wikipedia lists one row per continuous presidency; emit each 4-year inauguration."""
    if start is None:
        return []
    dates = [start]
    # End exclusive-ish: next inauguration must be strictly before term end
    # (Clinton 1993–2001 → 1993 and 1997; not 2001).
    cursor = start
    for _ in range(1, 6):  # at most 4-term FDR + buffer
        nxt = date(cursor.year + 4, cursor.month, cursor.day)
        if end is not None and nxt >= end:
            break
        # If still serving / open-ended, stop once we are past "today"+small buffer
        # handled by end=None only for current open row; still add if nxt is not far future
        if end is None and nxt.year > date.today().year + 1:
            break
        dates.append(nxt)
        cursor = nxt
    return dates


def parse_presidents(html: str) -> list[dict]:
    rows_out = []
    tables = pd.read_html(StringIO(html))
    t = tables[0]
    t.columns = [str(c) for c in t.columns]
    name_col = [c for c in t.columns if "name" in c.lower()][0]
    term_col = [c for c in t.columns if c.lower().startswith("term")][0]
    # also get hrefs from soup main table
    soup = BeautifulSoup(html, "lxml")
    main = soup.select("table.wikitable")[0]
    _, body = expand_table(main)
    href_by_name = {}
    for cells in body:
        if len(cells) < 3:
            continue
        name, _ = clean_person_name(cells[2]["text"])
        title = wiki_title_from_href(cells[2]["href"])
        if name and title:
            href_by_name[name] = title

    for _, r in t.iterrows():
        name, birth_hint = clean_person_name(str(r[name_col]))
        if not name:
            continue
        term = str(r[term_col])
        parts = re.split(r"[–—]", term, maxsplit=1)
        start = parse_date(parts[0] if parts else term)
        end = parse_date(parts[1]) if len(parts) > 1 else None
        # Open-ended current term ("Incumbent")
        if end is None and len(parts) > 1 and "incumbent" in parts[1].lower():
            end = None
        inaugurals = _expand_presidential_inaugurations(start, end) if start else []
        if not inaugurals and start:
            inaugurals = [start]
        for i, ina in enumerate(inaugurals):
            rows_out.append({
                "office": "president",
                "person": name,
                "wiki_title": href_by_name.get(name),
                "election_or_start_date": ina.isoformat(),
                "birth_date_hint": birth_hint.isoformat() if birth_hint else None,
                "source_url": "https://en.wikipedia.org/wiki/List_of_presidents_of_the_United_States",
                "scrape_notes": (
                    "wikipedia_list"
                    if i == 0
                    else f"wikipedia_list;expanded_term_{i+1}"
                ),
            })
    return rows_out


def parse_simple_list(html: str, office: str, source_url: str, min_rows: int = 10) -> list[dict]:
    """Parse the primary chronology table (prefer one with Party + Name columns)."""
    soup = BeautifulSoup(html, "lxml")
    candidates = []
    for table in soup.select("table.wikitable"):
        try:
            headers, body = expand_table(table)
        except Exception:  # noqa: BLE001
            continue
        if len(body) < min_rows:
            continue
        low = [h.lower() for h in headers]
        name_i = next((i for i, h in enumerate(low) if h == "name" or "name (" in h or h.endswith("name")), None)
        if name_i is None:
            name_i = next((i for i, h in enumerate(low) if "name" in h or "vice president" in h), None)
        term_i = next((i for i, h in enumerate(low) if h.startswith("term") or "tenure" in h or "took" in h), None)
        party_idxs = [i for i, h in enumerate(low) if h == "party" or h.startswith("party")]
        if name_i is None or term_i is None:
            continue
        # Prefer tables that include Party (main chronology), avoid "longest serving" rank tables
        score = len(body) + (50 if party_idxs else 0) - (30 if any(h == "rank" for h in low) else 0)
        candidates.append((score, name_i, term_i, party_idxs, body, headers))
    if not candidates:
        return []
    candidates.sort(key=lambda x: -x[0])
    _, name_i, term_i, party_idxs, body, headers = candidates[0]
    rows_out = []
    for cells in body:
        if max(name_i, term_i) >= len(cells):
            continue
        name, birth_hint = clean_person_name(cells[name_i]["text"])
        if not name:
            continue
        start = parse_date(cells[term_i]["text"])
        party = None
        # Wikipedia often has a blank color-swatch Party column before the named party
        for pi in reversed(party_idxs):
            if pi < len(cells) and cells[pi]["text"]:
                party = cells[pi]["text"]
                break
        rows_out.append({
            "office": office,
            "person": name,
            "wiki_title": wiki_title_from_href(cells[name_i]["href"]),
            "election_or_start_date": start.isoformat() if start else None,
            "birth_date_hint": birth_hint.isoformat() if birth_hint else None,
            "party": party,
            "source_url": source_url,
            "scrape_notes": "wikipedia_list",
        })
    return rows_out


def speaker_party_lookup(speaker_rows: list[dict]) -> dict[str, str]:
    """Map speaker name -> 'D'/'R' from parsed speaker rows."""
    out: dict[str, str] = {}
    for r in speaker_rows:
        party_txt = (r.get("party") or "").lower()
        name = r.get("person")
        if not name:
            continue
        if "democrat" in party_txt:
            out[name] = "D"
        elif "republican" in party_txt:
            out[name] = "R"
    return out


def parse_party_leaders(
    html: str,
    chamber: str,
    source_url: str,
    speaker_parties: dict[str, str] | None = None,
) -> list[dict]:
    """Parse Democratic/Republican leader columns; map to majority/minority."""
    soup = BeautifulSoup(html, "lxml")
    rows_out: list[dict] = []
    best = None
    for table in soup.select("table.wikitable"):
        try:
            headers, body = expand_table(table)
        except Exception:  # noqa: BLE001
            continue
        low = [h.lower() for h in headers]
        if not any("democratic leader" in h for h in low):
            continue
        if not any("republican leader" in h for h in low):
            continue
        if best is None or len(body) > len(best[1]):
            best = (headers, body, low)
    if best is None:
        log(f"WARN: no party-leader table found for {chamber}")
        return []
    headers, body, low = best
    dem_i = next(i for i, h in enumerate(low) if "democratic leader" in h)
    rep_i = next(i for i, h in enumerate(low) if "republican leader" in h)
    dates_i = next((i for i, h in enumerate(low) if "date" in h or "year" in h or "term" in h), None)
    maj_i = next((i for i, h in enumerate(low) if h.strip() == "majority"), None)
    speaker_i = next((i for i, h in enumerate(low) if "speaker" in h), None)
    speaker_parties = speaker_parties or {}

    last_majority_party = None
    for cells in body:
        maj_party = last_majority_party
        if maj_i is not None and maj_i < len(cells):
            mt = cells[maj_i]["text"].lower()
            if "democratic" in mt:
                maj_party = "D"
            elif "republican" in mt:
                maj_party = "R"
        if chamber == "house" and speaker_i is not None and speaker_i < len(cells):
            sp_name, _ = clean_person_name(cells[speaker_i]["text"])
            if sp_name and sp_name in speaker_parties:
                maj_party = speaker_parties[sp_name]
            else:
                # fuzzy: match last token / surname
                if sp_name:
                    for sn, party in speaker_parties.items():
                        if sn.split()[-1] == sp_name.split()[-1] and abs(len(sn) - len(sp_name)) <= 12:
                            maj_party = party
                            break
        if maj_party:
            last_majority_party = maj_party

        start = parse_date(cells[dates_i]["text"]) if dates_i is not None and dates_i < len(cells) else None
        if start is None:
            for c in cells:
                start = parse_date(c["text"])
                if start:
                    break

        for party, idx in (("D", dem_i), ("R", rep_i)):
            if idx >= len(cells):
                continue
            name, birth_hint = clean_person_name(cells[idx]["text"])
            if not name:
                continue
            if last_majority_party is None:
                office = f"{chamber}_party_leader_unclassified"
            elif party == last_majority_party:
                office = f"{chamber}_majority_leader"
            else:
                office = f"{chamber}_minority_leader"
            rows_out.append({
                "office": office,
                "person": name,
                "wiki_title": wiki_title_from_href(cells[idx]["href"]),
                "election_or_start_date": start.isoformat() if start else None,
                "birth_date_hint": birth_hint.isoformat() if birth_hint else None,
                "source_url": source_url,
                "scrape_notes": f"wikipedia_list;maj={last_majority_party}",
            })
    return rows_out


def batch_titles_to_qids(titles: list[str]) -> dict[str, str]:
    """Map Wikipedia titles -> Wikidata QIDs via MediaWiki pageprops (batched)."""
    mapping: dict[str, str] = {}
    cache_path = RAW / "wiki_title_to_qid.json"
    if cache_path.exists():
        mapping.update(json.loads(cache_path.read_text()))
    pending = [t for t in titles if t and t not in mapping]
    for i in range(0, len(pending), 40):
        chunk = pending[i:i + 40]
        params = {
            "action": "query",
            "prop": "pageprops",
            "ppprop": "wikibase_item",
            "redirects": "1",
            "titles": "|".join(chunk),
            "format": "json",
        }
        url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params)
        data = json.loads(http_get(url).decode())
        time.sleep(SLEEP)
        pages = data.get("query", {}).get("pages", {})
        # map normalized/redirected titles back
        normalized = {n["from"]: n["to"] for n in data.get("query", {}).get("normalized", [])}
        redirects = {r["from"]: r["to"] for r in data.get("query", {}).get("redirects", [])}
        title_to_page = {}
        for p in pages.values():
            title_to_page[p.get("title")] = p
        for orig in chunk:
            t = orig
            t = normalized.get(t, t)
            t = redirects.get(t, t)
            page = title_to_page.get(t)
            if not page:
                mapping[orig] = ""
                continue
            qid = (page.get("pageprops") or {}).get("wikibase_item", "")
            mapping[orig] = qid
        cache_path.write_text(json.dumps(mapping))
        log(f"  title->qid {min(i+40, len(pending))}/{len(pending)}")
    return mapping


def batch_qids_birth_sex(qids: list[str]) -> dict[str, dict]:
    cache_path = RAW / "wikidata_entity_cache.json"
    cache: dict[str, dict] = {}
    if cache_path.exists():
        cache.update(json.loads(cache_path.read_text()))
    pending = [q for q in qids if q and q not in cache]
    for i in range(0, len(pending), 40):
        chunk = pending[i:i + 40]
        url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode({
            "action": "wbgetentities",
            "ids": "|".join(chunk),
            "props": "claims",
            "format": "json",
        })
        data = json.loads(http_get(url).decode())
        time.sleep(SLEEP + 0.3)
        for qid, ent in data.get("entities", {}).items():
            claims = ent.get("claims", {})
            birth = None
            sex = None
            if "P569" in claims:
                try:
                    t = claims["P569"][0]["mainsnak"]["datavalue"]["value"]["time"]
                    birth = t.lstrip("+")[:10]
                    if birth.endswith("-00-00"):
                        birth = birth[:4] + "-01-01"
                    elif len(birth) >= 8 and birth[8:10] == "00":
                        birth = birth[:8] + "01"
                except (KeyError, IndexError, TypeError):
                    birth = None
            if "P21" in claims:
                try:
                    sex_qid = claims["P21"][0]["mainsnak"]["datavalue"]["value"]["id"]
                    sex = {"Q6581097": "male", "Q6581072": "female"}.get(sex_qid)
                except (KeyError, IndexError, TypeError):
                    sex = None
            cache[qid] = {"birth": birth, "sex": sex}
        cache_path.write_text(json.dumps(cache))
        log(f"  qid claims {min(i+40, len(pending))}/{len(pending)}")
    return cache


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    titles = sorted({t for t in df["wiki_title"].dropna().unique() if t})
    log(f"resolving {len(titles)} wikipedia titles to wikidata")
    title_qid = batch_titles_to_qids(titles)
    qids = sorted({q for q in title_qid.values() if q})
    log(f"fetching claims for {len(qids)} qids")
    claims = batch_qids_birth_sex(qids)

    births, sexes, qid_col = [], [], []
    for _, row in df.iterrows():
        title = row.get("wiki_title")
        qid = title_qid.get(title, "") if title else ""
        birth = claims.get(qid, {}).get("birth") if qid else None
        sex = claims.get(qid, {}).get("sex") if qid else None
        if not birth and row.get("birth_date_hint"):
            birth = str(row["birth_date_hint"])[:10]
        if not sex:
            sex = "male"
        births.append(birth)
        sexes.append(sex)
        qid_col.append(qid or None)
    out = df.copy()
    out["wikidata_qid"] = qid_col
    out["birth_date"] = births
    out["sex"] = sexes
    return out


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    OUT_PARQUET.parent.mkdir(parents=True, exist_ok=True)

    html_pres = fetch_wiki_html(PAGES["president"])
    html_vp = fetch_wiki_html(PAGES["vice_president"])
    html_spk = fetch_wiki_html(PAGES["house_speaker"])
    html_house = fetch_wiki_html(PAGES["house_leaders"])
    html_sen_gov = load_or_fetch_html(SENATE_GOV_RAW, http_get)

    records: list[dict] = []
    records += parse_presidents(html_pres)
    log(f"presidents: {sum(1 for r in records if r['office']=='president')}")
    vp = parse_simple_list(
        html_vp, "vice_president",
        "https://en.wikipedia.org/wiki/List_of_vice_presidents_of_the_United_States",
    )
    log(f"vice_presidents: {len(vp)}")
    records += vp
    sp = parse_simple_list(
        html_spk, "house_speaker",
        "https://en.wikipedia.org/wiki/List_of_speakers_of_the_United_States_House_of_Representatives",
    )
    log(f"speakers: {len(sp)}")
    records += sp

    sp_parties = speaker_party_lookup(sp)
    log(f"speaker party map size: {len(sp_parties)}")
    # Official Senate Historical Office list (includes pre-1919 floor leaders)
    sen = parse_senate_gov_html(html_sen_gov)
    house = parse_party_leaders(
        html_house, "house",
        "https://en.wikipedia.org/wiki/Party_leaders_of_the_United_States_House_of_Representatives",
        speaker_parties=sp_parties,
    )
    log(f"senate party-leader rows (senate.gov): {len(sen)}")
    log(f"house party-leader rows: {len(house)}")
    records.extend(sen)
    records.extend(house)

    raw = pd.DataFrame(records)
    n_unclass = int(raw["office"].str.contains("unclassified", na=False).sum())
    if n_unclass:
        log(f"dropping unclassified party-leader rows: {n_unclass}")
    raw = raw[~raw["office"].str.contains("unclassified", na=False)]
    raw = raw.drop_duplicates(
        subset=["office", "person", "election_or_start_date"], keep="first"
    ).reset_index(drop=True)

    # Collapse consecutive same person for congressional leadership tables only
    # (Wikipedia repeats per Congress). Do NOT collapse presidents — each
    # inauguration (incl. Clinton/Trump second terms) is a separate row.
    raw = raw.sort_values(["office", "election_or_start_date", "person"]).reset_index(drop=True)
    keep = []
    prev = None
    for _, r in raw.iterrows():
        key = (r["office"], r["person"])
        if r["office"] != "president" and prev == key:
            continue
        keep.append(r)
        prev = key
    raw = pd.DataFrame(keep).reset_index(drop=True)
    log(f"unique rows before enrich: {len(raw)}")
    (RAW / "leaders_scraped_pre_wikidata.json").write_text(
        raw.to_json(orient="records", indent=2)
    )

    enriched = enrich(raw)
    enriched.to_parquet(OUT_PARQUET, index=False)
    summary = {
        "n_rows": len(enriched),
        "by_office": enriched.groupby("office").size().to_dict(),
        "missing_start": int(enriched["election_or_start_date"].isna().sum()),
        "missing_birth": int(enriched["birth_date"].isna().sum()),
        "missing_qid": int(enriched["wikidata_qid"].isna().sum()),
        "out": str(OUT_PARQUET),
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(f"Wrote {OUT_PARQUET}")
    log(json.dumps(summary["by_office"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

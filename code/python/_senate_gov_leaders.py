"""Parse official Senate.gov majority/minority leader list.

Source: https://www.senate.gov/senators/majority-minority-leaders.htm
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup

SOURCE_URL = "https://www.senate.gov/senators/majority-minority-leaders.htm"

# Mid-congress succession dates from Senate.gov footnotes (and 107th/117th notes).
# Keyed by normalized person name (see normalize_person).
TRANSITION_DATES: dict[str, date] = {
    "david turpie": date(1898, 4, 29),
    "joseph c. s. blackburn": date(1906, 6, 9),
    "hernando d. money": date(1909, 12, 9),
    "henry c. lodge": date(1918, 8, 25),  # minority / Republican leader after Gallinger
    "oscar w. underwood": date(1920, 4, 27),
    "charles curtis": date(1924, 11, 28),
    "alben w. barkley": date(1937, 7, 22),
    "h. styles bridges": date(1952, 1, 8),
    "william f. knowland": date(1953, 8, 4),
    "hugh d. scott, jr.": date(1969, 9, 24),
    "trent lott": date(1996, 6, 12),
}

# Display name -> Wikipedia title for Wikidata birth lookup
WIKI_TITLE: dict[str, str] = {
    "Arthur P. Gorman": "Arthur_P._Gorman",
    "David Turpie": "David_Turpie",
    "James K. Jones": "James_K._Jones",
    "Joseph C. S. Blackburn": "Joseph_Clay_Stiles_Blackburn",
    "Charles A. Culberson": "Charles_Allen_Culberson",
    "Hernando D. Money": "Hernando_Money",
    "Thomas S. Martin": "Thomas_S._Martin",
    "John W. Kern": "John_W._Kern",
    "Jacob H. Gallinger": "Jacob_Harold_Gallinger",
    "Henry C. Lodge": "Henry_Cabot_Lodge",
    "Oscar W. Underwood": "Oscar_Underwood",
    "Charles Curtis": "Charles_Curtis",
    "Joseph T. Robinson": "Joseph_Taylor_Robinson",
    "James E. Watson": "James_Eli_Watson",
    "Charles L. McNary": "Charles_L._McNary",
    "Alben W. Barkley": "Alben_W._Barkley",
    "Wallace H. White, Jr.": "Wallace_H._White",
    "Scott W. Lucas": "Scott_W._Lucas",
    "Kenneth S. Wherry": "Kenneth_S._Wherry",
    "Ernest W. McFarland": "Ernest_McFarland",
    "H. Styles Bridges": "Styles_Bridges",
    "Robert A. Taft": "Robert_A._Taft",
    "William F. Knowland": "William_Knowland",
    "Lyndon B. Johnson": "Lyndon_B._Johnson",
    "Everett M. Dirksen": "Everett_Dirksen",
    "Michael J. Mansfield": "Mike_Mansfield",
    "Hugh D. Scott, Jr.": "Hugh_Scott",
    "Robert C. Byrd": "Robert_Byrd",
    "Howard H. Baker, Jr.": "Howard_Baker",
    "Robert J. Dole (Bob)": "Bob_Dole",
    "George J. Mitchell": "George_J._Mitchell",
    "Trent Lott": "Trent_Lott",
    "Thomas A. Daschle": "Tom_Daschle",
    "William H. Frist": "Bill_Frist",
    "Harry Reid": "Harry_Reid",
    "Mitch McConnell": "Mitch_McConnell",
    "Charles E. Schumer": "Chuck_Schumer",
    "John Thune": "John_Thune",
}

# Preferred short display names (match existing panel style where useful)
DISPLAY_NAME: dict[str, str] = {
    "Henry C. Lodge": "Henry Cabot Lodge",
    "Oscar W. Underwood": "Oscar Underwood",
    "Joseph T. Robinson": "Joseph T. Robinson",
    "Ernest W. McFarland": "Ernest McFarland",
    "William F. Knowland": "William Knowland",
    "Michael J. Mansfield": "Mike Mansfield",
    "Hugh D. Scott, Jr.": "Hugh Scott",
    "Robert C. Byrd": "Robert Byrd",
    "Howard H. Baker, Jr.": "Howard Baker",
    "Robert J. Dole (Bob)": "Bob Dole",
    "George J. Mitchell": "George Mitchell",
    "Thomas A. Daschle": "Tom Daschle",
    "William H. Frist": "Bill Frist",
    "Charles E. Schumer": "Chuck Schumer",
    "Wallace H. White, Jr.": "Wallace H. White",
    "H. Styles Bridges": "Styles Bridges",
    "Everett M. Dirksen": "Everett Dirksen",
}


def normalize_person(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip().lower()


def congress_start(year: int) -> date:
    """First day of a Congress (Mar 4 pre-20th Amendment; Jan 3 thereafter)."""
    if year >= 1935:
        return date(year, 1, 3)
    return date(year, 3, 4)


def parse_congress_years(cell_text: str) -> tuple[int, int] | None:
    m = re.search(r"(\d{4})\s*[–—\-]\s*(\d{4})", cell_text)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r"(\d{4})_(\d{4})", cell_text)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None


def extract_leaders(cell) -> list[str]:
    """Extract full names from Senate.gov leader cell links."""
    names: list[str] = []
    for a in cell.find_all("a"):
        href = a.get("href") or ""
        if href.startswith("#"):
            continue
        text = a.get_text(" ", strip=True)
        text = re.sub(r"\s+", " ", text)
        # "Arthur P. Gorman(D-MD)" or "Arthur P. Gorman (D-MD)"
        m = re.match(r"(.+?)\s*\(([DR])-[A-Z]{2}\)\s*$", text)
        if not m:
            continue
        name = m.group(1).strip()
        name = re.sub(r"\s+", " ", name)
        if name and name not in names:
            names.append(name)
    return names


def wiki_title_for(name: str) -> str:
    if name in WIKI_TITLE:
        return WIKI_TITLE[name]
    # strip Jr./Sr. and parenthetical nicknames
    t = re.sub(r"\s*\([^)]*\)\s*", " ", name)
    t = re.sub(r",?\s*(Jr\.|Sr\.|II|III|IV)\s*$", "", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip()
    return t.replace(" ", "_")


def display_name_for(name: str) -> str:
    return DISPLAY_NAME.get(name, name)


def parse_senate_gov_html(html: str) -> list[dict]:
    """Return leader spell-start rows (majority/minority) from Senate.gov HTML."""
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", id="SortableData_table")
    if table is None:
        table = soup.find("table")
    if table is None:
        return []

    # Events: (date, office, person_raw|None). None clears the current holder
    # (Senate.gov uses "–" when that party held no floor-leader seat).
    events: list[tuple[date, str, str | None]] = []

    for tr in table.find_all("tr"):
        cells = tr.find_all("td")
        if len(cells) < 3:
            continue
        years = parse_congress_years(cells[0].get_text(" ", strip=True))
        if years is None:
            continue
        start_y, _ = years
        cstart = congress_start(start_y)

        for office, cell in (
            ("senate_majority_leader", cells[1]),
            ("senate_minority_leader", cells[2]),
        ):
            names = extract_leaders(cell)
            if not names:
                events.append((cstart, office, None))
                continue
            for i, raw_name in enumerate(names):
                if i == 0:
                    d = cstart
                else:
                    d = TRANSITION_DATES.get(normalize_person(raw_name), date(start_y + 1, 7, 1))
                events.append((d, office, raw_name))

    # 107th Congress party-control flips (footnote 16)
    events.extend([
        (date(2001, 1, 20), "senate_majority_leader", "Trent Lott"),
        (date(2001, 6, 6), "senate_majority_leader", "Thomas A. Daschle"),
        (date(2001, 1, 20), "senate_minority_leader", "Thomas A. Daschle"),
        (date(2001, 6, 6), "senate_minority_leader", "Trent Lott"),
    ])

    # 117th: switch was Jan 20, 2021 (footnote 17), not Jan 3
    events = [
        e for e in events
        if not (
            e[0] == date(2021, 1, 3)
            and e[2] is not None
            and normalize_person(e[2]) in {"charles e. schumer", "mitch mcconnell"}
        )
    ]
    events.extend([
        (date(2021, 1, 20), "senate_majority_leader", "Charles E. Schumer"),
        (date(2021, 1, 20), "senate_minority_leader", "Mitch McConnell"),
    ])

    events.sort(key=lambda e: (e[1], e[0], e[2] or ""))

    rows: list[dict] = []
    current: dict[str, str | None] = {}
    for d, office, raw_name in events:
        if raw_name is None:
            current[office] = None
            continue
        key = normalize_person(raw_name)
        if current.get(office) == key:
            continue
        current[office] = key
        rows.append({
            "office": office,
            "person": display_name_for(raw_name),
            "wiki_title": wiki_title_for(raw_name),
            "election_or_start_date": d.isoformat(),
            "birth_date_hint": None,
            "source_url": SOURCE_URL,
            "scrape_notes": "senate_gov_official_list",
        })
    rows.sort(key=lambda r: (r["office"], r["election_or_start_date"], r["person"]))
    return rows


def load_or_fetch_html(path: Path, fetch_fn) -> str:
    """Use cached HTML if present; otherwise fetch via fetch_fn(url)->bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 1000:
        return path.read_text(errors="replace")
    html = fetch_fn(SOURCE_URL).decode("utf-8", errors="replace")
    path.write_text(html)
    return html

#!/usr/bin/env python3
"""Build all-senators panel from unitedstates/congress-legislators YAML.

One row per Senate term start (initial seating or re-election seating).
Election year inferred from term start (Jan–Mar starts → prior calendar year).
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import yaml

PROJECT = Path(__file__).resolve().parents[2]
RAW = PROJECT / "data/raw/congress"
FILES = [
    RAW / "legislators-historical.yaml",
    RAW / "legislators-current.yaml",
]
OUT = PROJECT / "data/intermediate/senators_panel.parquet"
OUT_JSON = PROJECT / "outputs/11_build_senators_panel.json"


def log(msg: str) -> None:
    print(f"[11_senators_panel] {msg}", flush=True)


def parse_ymd(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def age_completed(birth: date, start: date) -> int | None:
    if birth is None or start is None:
        return None
    years = start.year - birth.year
    if (start.month, start.day) < (birth.month, birth.day):
        years -= 1
    return years


def infer_election_year(start: date) -> int:
    """Map term start to election year (regular Senate elections in November)."""
    if start.month <= 3:
        return start.year - 1
    return start.year


def load_people() -> list[dict]:
    people = []
    for path in FILES:
        if not path.exists():
            raise FileNotFoundError(
                f"Missing {path}. Download from "
                "https://github.com/unitedstates/congress-legislators"
            )
        log(f"loading {path.name}")
        people.extend(yaml.safe_load(path.read_text()) or [])
    return people


def main() -> int:
    people = load_people()
    rows = []
    for p in people:
        bio = p.get("bio") or {}
        name = p.get("name") or {}
        ids = p.get("id") or {}
        person = (
            name.get("official_full")
            or " ".join(x for x in [name.get("first"), name.get("last")] if x)
        )
        birth = parse_ymd(bio.get("birthday"))
        gender = (bio.get("gender") or "").upper()
        sex = "female" if gender == "F" else "male"
        for t in p.get("terms") or []:
            if t.get("type") != "sen":
                continue
            start = parse_ymd(t.get("start"))
            end = parse_ymd(t.get("end"))
            if start is None:
                continue
            age = age_completed(birth, start) if birth else None
            rows.append({
                "office": "senator",
                "person": person,
                "bioguide": ids.get("bioguide"),
                "wikidata_qid": ids.get("wikidata"),
                "sex": sex,
                "sex_table": sex,
                "birth_date": birth.isoformat() if birth else None,
                "birth_year": birth.year if birth else None,
                "election_or_start_date": start.isoformat(),
                "term_end_date": end.isoformat() if end else None,
                "election_year": infer_election_year(start),
                "term_start_year": start.year,
                "age_at_election": age,
                "state": t.get("state"),
                "senate_class": t.get("class"),
                "party": t.get("party"),
                "source_url": "https://github.com/unitedstates/congress-legislators",
            })

    df = pd.DataFrame(rows)
    df = df.drop_duplicates(
        subset=["bioguide", "election_or_start_date"], keep="first"
    )
    # Prefer historical then current without dupes already handled
    df = df.sort_values(["election_year", "person"]).reset_index(drop=True)
    df["term_index"] = df.groupby("bioguide").cumcount() + 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT, index=False)

    summary = {
        "n_terms": len(df),
        "n_people": int(df["bioguide"].nunique()),
        "election_year_range": [int(df.election_year.min()), int(df.election_year.max())],
        "missing_birth": int(df["birth_date"].isna().sum()),
        "missing_age": int(df["age_at_election"].isna().sum()),
        "n_female_terms": int((df["sex"] == "female").sum()),
        "out": str(OUT),
        "source": "unitedstates/congress-legislators (historical + current YAML)",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(f"Wrote {OUT}: {summary['n_terms']} terms, {summary['n_people']} people")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

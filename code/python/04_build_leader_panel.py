#!/usr/bin/env python3
"""Clean leaders_raw -> leaders_panel with ages and SSA coverage flags."""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pandas as pd

PROJECT = Path(__file__).resolve().parents[2]
SRC = PROJECT / "data/intermediate/leaders_raw.parquet"
OUT = PROJECT / "data/intermediate/leaders_panel.parquet"
OUT_JSON = PROJECT / "outputs/04_build_leader_panel.json"


def log(msg: str) -> None:
    print(f"[04_build_leader_panel] {msg}", flush=True)


def parse_iso(s) -> date | None:
    if s is None or (isinstance(s, float) and pd.isna(s)):
        return None
    s = str(s)[:10]
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def age_completed(birth: date, start: date) -> int | None:
    if birth is None or start is None:
        return None
    years = start.year - birth.year
    if (start.month, start.day) < (birth.month, birth.day):
        years -= 1
    return years


def main() -> int:
    if not SRC.exists():
        log(f"ERROR: missing {SRC}")
        return 1
    df = pd.read_parquet(SRC)
    birth_dates = df["birth_date"].map(parse_iso)
    start_dates = df["election_or_start_date"].map(parse_iso)
    df = df.copy()
    df["birth_date"] = birth_dates.map(lambda d: d.isoformat() if d else None)
    df["election_or_start_date"] = start_dates.map(lambda d: d.isoformat() if d else None)
    df["birth_year"] = birth_dates.map(lambda d: d.year if d else pd.NA).astype("Int64")
    df["election_year"] = start_dates.map(lambda d: d.year if d else pd.NA).astype("Int64")
    df["age_at_election"] = [
        age_completed(b, s) for b, s in zip(birth_dates, start_dates)
    ]
    df["sex"] = df["sex"].fillna("male")
    df["sex_table"] = df["sex"].map(
        lambda s: "female" if str(s).lower().startswith("f") else "male"
    )

    # term index within office by start date
    df = df.sort_values(["office", "election_or_start_date", "person"]).reset_index(drop=True)
    df["term_index"] = df.groupby("office").cumcount() + 1

    # coverage flags
    reasons = []
    for _, r in df.iterrows():
        if pd.isna(r["election_year"]) or pd.isna(r["birth_year"]) or r["age_at_election"] is None:
            reasons.append("missing_dates_or_age")
        elif int(r["election_year"]) < 1900:
            reasons.append("election_before_1900")
        elif int(r["birth_year"]) < 1900:
            reasons.append("birth_before_1900")
        else:
            reasons.append(None)
    df["metric_na_reason"] = reasons
    df["in_ssa_analysis_sample"] = df["metric_na_reason"].isna()

    # drop rows with no person/office, and vacancy placeholders from Wikipedia
    df = df.dropna(subset=["person", "office"])
    vacancy = df["person"].astype(str).str.contains(
        r"vacant|acting|pro\s*tempore|office vacant", case=False, na=False
    )
    if vacancy.any():
        log(f"dropping vacancy/placeholder rows: {int(vacancy.sum())}")
        df = df.loc[~vacancy].copy()
    # keep plausible ages
    df.loc[
        df["age_at_election"].notna()
        & ((df["age_at_election"] < 25) | (df["age_at_election"] > 100)),
        "scrape_notes",
    ] = df["scrape_notes"].fillna("") + ";age_outlier_flag"

    cols = [
        "office", "person", "sex", "sex_table", "wikidata_qid",
        "birth_date", "election_or_start_date", "birth_year", "election_year",
        "age_at_election", "term_index", "source_url", "scrape_notes",
        "metric_na_reason", "in_ssa_analysis_sample",
    ]
    for c in cols:
        if c not in df.columns:
            df[c] = None
    out = df[cols].copy()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT, index=False)

    summary = {
        "n_rows": len(out),
        "n_ssa_sample": int(out["in_ssa_analysis_sample"].sum()),
        "by_office": out.groupby("office").size().to_dict(),
        "by_office_ssa": out[out.in_ssa_analysis_sample].groupby("office").size().to_dict(),
        "metric_na_reason_counts": out["metric_na_reason"].value_counts(dropna=False).to_dict(),
        "out": str(OUT),
    }
    # stringify NA key
    summary["metric_na_reason_counts"] = {
        ("ok" if (k is None or (isinstance(k, float) and pd.isna(k))) else str(k)): int(v)
        for k, v in summary["metric_na_reason_counts"].items()
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(f"Wrote {OUT} ({len(out)} rows; SSA sample {summary['n_ssa_sample']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

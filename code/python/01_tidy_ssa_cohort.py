#!/usr/bin/env python3
"""Tidy SSA cohort life tables (male/female, Alt2 TR2024) to parquet."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from _life_table import keep_complete_ages, parse_ssa_life_table_text

PROJECT = Path(__file__).resolve().parents[2]
RAW = PROJECT / "data/raw/ssa"
OUT_DIR = PROJECT / "data/intermediate"
OUT_JSON = PROJECT / "outputs/01_tidy_ssa_cohort.json"

SOURCES = {
    "male": RAW / "ssa_cohort_male_alt2_TR2024.txt",
    "female": RAW / "ssa_cohort_female_alt2_TR2024.txt",
}


def log(msg: str) -> None:
    print(f"[01_tidy_ssa_cohort] {msg}", flush=True)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    summary = {"files": {}}
    for sex, src in SOURCES.items():
        if not src.exists():
            log(f"ERROR: missing {src}")
            return 1
        df = parse_ssa_life_table_text(src, year_col="cohort")
        n_raw = len(df)
        df = keep_complete_ages(df, "cohort", min_ages=120)
        out = OUT_DIR / f"ssa_cohort_{sex}.parquet"
        df.to_parquet(out, index=False)
        summary["files"][sex] = {
            "source": str(src),
            "source_bytes": src.stat().st_size,
            "rows_raw": n_raw,
            "rows_complete": len(df),
            "cohort_min": int(df.cohort.min()),
            "cohort_max": int(df.cohort.max()),
            "out": str(out),
        }
        log(
            f"{sex}: cohorts {df.cohort.min()}-{df.cohort.max()} "
            f"({len(df):,} rows) -> {out.name}"
        )

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(f"Wrote {OUT_JSON}")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())

#!/usr/bin/env python3
"""Tidy SSA period life tables and Lexis-fill gaps from cohort tables.

Combines:
  - historical period files (complete years ~1900-2000)
  - Alt2 projected period files (~2022-2100)
  - Lexis diagonal from cohort tables for any missing (year, age)

Output: data/intermediate/ssa_period_{male,female}.parquet
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from _life_table import (
    keep_complete_ages,
    parse_ssa_life_table_text,
    period_from_cohort_lexis,
)

PROJECT = Path(__file__).resolve().parents[2]
RAW = PROJECT / "data/raw/ssa"
INTER = PROJECT / "data/intermediate"
OUT_JSON = PROJECT / "outputs/02_tidy_ssa_period.json"

PERIOD_SOURCES = {
    "male": [
        RAW / "ssa_period_male_hist_TR2024.txt",
        RAW / "ssa_period_male_alt2_TR2024.txt",
    ],
    "female": [
        RAW / "ssa_period_female_hist_TR2024.txt",
        RAW / "ssa_period_female_alt2_TR2024.txt",
    ],
}


def log(msg: str) -> None:
    print(f"[02_tidy_ssa_period] {msg}", flush=True)


def load_period_files(paths: list[Path]) -> pd.DataFrame:
    frames = []
    for p in paths:
        if not p.exists():
            log(f"WARN: missing {p}")
            continue
        df = parse_ssa_life_table_text(p, year_col="year")
        df = keep_complete_ages(df, "year", min_ages=120)
        df["source_file"] = p.name
        frames.append(df)
        log(f"  {p.name}: years {df.year.min()}-{df.year.max()} ({len(df):,} rows)")
    if not frames:
        raise FileNotFoundError("no period source files found")
    out = pd.concat(frames, ignore_index=True)
    # Prefer hist/alt2 direct rows; drop duplicate (year, age) keeping first
    out = out.sort_values(["year", "age"]).drop_duplicates(["year", "age"], keep="first")
    return out


def main() -> int:
    INTER.mkdir(parents=True, exist_ok=True)
    summary = {"files": {}}
    for sex, paths in PERIOD_SOURCES.items():
        log(f"sex={sex}")
        direct = load_period_files(paths)
        direct["period_source"] = "ssa_period_file"

        cohort_path = INTER / f"ssa_cohort_{sex}.parquet"
        if not cohort_path.exists():
            log(f"ERROR: run 01_tidy_ssa_cohort.py first ({cohort_path})")
            return 1
        cohort = pd.read_parquet(cohort_path)
        lexis = period_from_cohort_lexis(cohort)
        lexis["period_source"] = "cohort_lexis"
        lexis["source_file"] = cohort_path.name

        # Fill only years/ages missing from direct period files
        key = ["year", "age"]
        merged = direct[key + ["qx", "lx", "dx", "Lx", "Tx", "ex", "period_source"]].merge(
            lexis[key + ["qx", "lx", "dx", "Lx", "Tx", "ex", "period_source"]],
            on=key,
            how="outer",
            suffixes=("_dir", "_lex"),
        )
        for col in ["qx", "lx", "dx", "Lx", "Tx", "ex"]:
            merged[col] = merged[f"{col}_dir"].combine_first(merged[f"{col}_lex"])
        merged["period_source"] = merged["period_source_dir"].combine_first(
            merged["period_source_lex"]
        )
        out = merged[key + ["qx", "lx", "dx", "Lx", "Tx", "ex", "period_source"]].copy()
        out = out.dropna(subset=["qx"]).sort_values(key).reset_index(drop=True)

        dest = INTER / f"ssa_period_{sex}.parquet"
        out.to_parquet(dest, index=False)
        n_lex = int((out["period_source"] == "cohort_lexis").sum())
        summary["files"][sex] = {
            "rows": len(out),
            "year_min": int(out.year.min()),
            "year_max": int(out.year.max()),
            "rows_from_lexis": n_lex,
            "out": str(dest),
        }
        log(f"  wrote {dest.name}: years {out.year.min()}-{out.year.max()}, "
            f"{len(out):,} rows ({n_lex:,} Lexis-filled)")

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(f"Wrote {OUT_JSON}")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())

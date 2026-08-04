#!/usr/bin/env python3
"""Tidy Sweden HMD cohort life tables for president birth cohorts.

Source: /Users/jasonfletcher/Dropbox/AI Agents/Cursor Projects/data/hmd_statistics_20251211
  - c_lt_male/mltcoh_1x1 (cohorts 1751–1933)
  - c_lt_female/fltcoh_1x1
  - c_death_rates/cMx_1x1 for later cohorts (life table from q=1-exp(-mx))
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from _hmd_sweden import HMD_ROOT, build_sweden_cohort_table

PROJECT = Path(__file__).resolve().parents[2]
INTER = PROJECT / "data/intermediate"
PANEL = INTER / "leaders_panel.parquet"
OUT_JSON = PROJECT / "outputs/07_tidy_hmd_sweden_cohort.json"


def log(msg: str) -> None:
    print(f"[07_tidy_sweden] {msg}", flush=True)


def main() -> int:
    if not HMD_ROOT.exists():
        log(f"ERROR: missing HMD root {HMD_ROOT}")
        return 1
    if not PANEL.exists():
        log(f"ERROR: missing {PANEL} — run 04_build_leader_panel.py first")
        return 1

    panel = pd.read_parquet(PANEL)
    pres = panel[panel["office"] == "president"]
    cohorts = set(int(y) for y in pres["birth_year"].dropna().astype(int).unique())
    # pad a bit for QC / nearby ages
    if cohorts:
        cohorts |= set(range(min(cohorts) - 5, max(cohorts) + 6))
    log(f"president birth cohorts requested: {min(cohorts)}–{max(cohorts)} (n={len(cohorts)})")

    INTER.mkdir(parents=True, exist_ok=True)
    summary = {"hmd_root": str(HMD_ROOT), "files": {}}
    for sex in ("male", "female"):
        log(f"building Sweden {sex}…")
        df = build_sweden_cohort_table(sex, cohorts=cohorts)
        out = INTER / f"hmd_sweden_cohort_{sex}.parquet"
        df.to_parquet(out, index=False)
        by_src = df.groupby("source")["cohort"].nunique().to_dict() if len(df) else {}
        summary["files"][sex] = {
            "out": str(out),
            "rows": len(df),
            "cohort_min": int(df.cohort.min()) if len(df) else None,
            "cohort_max": int(df.cohort.max()) if len(df) else None,
            "n_cohorts": int(df.cohort.nunique()) if len(df) else 0,
            "cohorts_by_source": by_src,
        }
        log(
            f"  {sex}: cohorts {summary['files'][sex]['cohort_min']}–"
            f"{summary['files'][sex]['cohort_max']} "
            f"({summary['files'][sex]['n_cohorts']} cohorts, {len(df):,} rows) -> {out.name}"
        )

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(f"Wrote {OUT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

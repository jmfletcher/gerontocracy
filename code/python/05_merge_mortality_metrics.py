#!/usr/bin/env python3
"""Merge SSA cohort/period metrics onto the leader panel."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from _life_table import lookup_cohort_metrics, lookup_period_qx

PROJECT = Path(__file__).resolve().parents[2]
INTER = PROJECT / "data/intermediate"
PANEL = INTER / "leaders_panel.parquet"
OUT = INTER / "leaders_with_mortality.parquet"
OUT_CSV = PROJECT / "outputs/tables/leaders_with_mortality.csv"
OUT_JSON = PROJECT / "outputs/05_merge_mortality_metrics.json"


def log(msg: str) -> None:
    print(f"[05_merge_mortality] {msg}", flush=True)


def main() -> int:
    if not PANEL.exists():
        log(f"ERROR: missing {PANEL}")
        return 1
    panel = pd.read_parquet(PANEL)
    cohorts = {
        "male": pd.read_parquet(INTER / "ssa_cohort_male.parquet"),
        "female": pd.read_parquet(INTER / "ssa_cohort_female.parquet"),
    }
    periods = {
        "male": pd.read_parquet(INTER / "ssa_period_male.parquet"),
        "female": pd.read_parquet(INTER / "ssa_period_female.parquet"),
    }

    rows = []
    for _, r in panel.iterrows():
        rec = r.to_dict()
        sex = r["sex_table"] if r["sex_table"] in ("male", "female") else "male"
        age = r["age_at_election"]
        byear = r["birth_year"]
        eyear = r["election_year"]
        reason = r["metric_na_reason"]
        if pd.isna(reason):
            reason = None

        ex = surv = pqx = cqx = None
        expected_aad = None
        period_source = None

        if reason is None and pd.notna(age) and pd.notna(byear) and pd.notna(eyear):
            age_i = int(age)
            b_i = int(byear)
            t_i = int(eyear)
            cm = lookup_cohort_metrics(cohorts[sex], b_i, age_i)
            ex, surv, cqx = cm["ex_remaining"], cm["cohort_survival"], cm["cohort_qx"]
            pqx = lookup_period_qx(periods[sex], t_i, age_i)
            if pqx is None and cqx is not None:
                # Lexis identity fallback already in period parquet; if still missing, use cohort qx
                pqx = cqx
                period_source = "cohort_qx_fallback"
            else:
                # check period_source column if available
                prow = periods[sex][
                    (periods[sex]["year"] == t_i) & (periods[sex]["age"] == age_i)
                ]
                if not prow.empty and "period_source" in prow.columns:
                    period_source = str(prow.iloc[0]["period_source"])
                else:
                    period_source = "ssa_period"
            if ex is None:
                reason = "cohort_age_not_found"
            if ex is not None:
                expected_aad = age_i + ex
        rec.update({
            "ex_remaining": ex,
            "cohort_survival": surv,
            "period_qx": pqx,
            "cohort_qx_at_election": cqx,
            "expected_age_at_death": expected_aad,
            "period_qx_source": period_source,
            "metric_na_reason": reason,
            "in_ssa_analysis_sample": reason is None and ex is not None and pqx is not None,
        })
        rows.append(rec)

    out = pd.DataFrame(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT, index=False)
    out.to_csv(OUT_CSV, index=False)

    sample = out[out["in_ssa_analysis_sample"]]
    summary = {
        "n_rows": len(out),
        "n_ssa_sample": len(sample),
        "mean_age": float(sample["age_at_election"].mean()) if len(sample) else None,
        "mean_ex_remaining": float(sample["ex_remaining"].mean()) if len(sample) else None,
        "mean_cohort_survival": float(sample["cohort_survival"].mean()) if len(sample) else None,
        "mean_period_qx": float(sample["period_qx"].mean()) if len(sample) else None,
        "by_office_n": sample.groupby("office").size().to_dict(),
        "out": str(OUT),
        "out_csv": str(OUT_CSV),
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(f"Wrote {OUT} (SSA sample n={len(sample)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

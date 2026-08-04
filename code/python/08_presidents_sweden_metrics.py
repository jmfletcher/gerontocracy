#!/usr/bin/env python3
"""Merge US presidents with Sweden HMD cohort mortality (incl. forecast fill)."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from _hmd_sweden import extend_cohorts_with_forecasts, lookup_sweden_metrics

PROJECT = Path(__file__).resolve().parents[2]
INTER = PROJECT / "data/intermediate"
PANEL = INTER / "leaders_panel.parquet"
OUT = INTER / "presidents_sweden_mortality.parquet"
OUT_CSV = PROJECT / "outputs/tables/presidents_sweden_mortality.csv"
OUT_JSON = PROJECT / "outputs/08_presidents_sweden_metrics.json"


def log(msg: str) -> None:
    print(f"[08_pres_sweden] {msg}", flush=True)


def main() -> int:
    if not PANEL.exists():
        log(f"ERROR: missing {PANEL}")
        return 1
    panel = pd.read_parquet(PANEL)
    pres = panel[panel["office"] == "president"].copy()
    cohorts = set(int(y) for y in pres["birth_year"].dropna().astype(int).unique())
    cohorts |= set(range(min(cohorts) - 1, max(cohorts) + 2)) if cohorts else set()

    sweden = {}
    for sex in ("male", "female"):
        # Prefer extended tables (period Lexis + held-forward forecast)
        ext = INTER / f"hmd_sweden_cohort_{sex}_extended.parquet"
        if ext.exists():
            df = pd.read_parquet(ext)
            have = set(df["cohort"].unique())
            if cohorts.issubset(have):
                sweden[sex] = df
                log(f"using existing extended Sweden {sex}")
                continue
        log(f"building extended Sweden {sex}…")
        df = extend_cohorts_with_forecasts(sex, cohorts=cohorts, age_max=110)
        df.to_parquet(ext, index=False)
        sweden[sex] = df

    if "female" not in sweden:
        sweden["female"] = sweden["male"]

    pres = pres.sort_values("election_or_start_date").reset_index(drop=True)
    rows = []
    for _, r in pres.iterrows():
        rec = r.to_dict()
        sex = r["sex_table"] if r.get("sex_table") in ("male", "female") else "male"
        reason = None
        ex = surv = qx = src = None
        expected_aad = None

        if pd.isna(r["birth_year"]) or pd.isna(r["age_at_election"]) or pd.isna(r["election_year"]):
            reason = "missing_dates_or_age"
        else:
            m = lookup_sweden_metrics(sweden[sex], int(r["birth_year"]), int(r["age_at_election"]))
            ex, surv, qx, src = (
                m["ex_remaining"], m["cohort_survival"], m["cohort_qx"], m["sweden_source"]
            )
            if ex is None and qx is None:
                reason = "sweden_cohort_age_not_found"
            elif ex is not None:
                expected_aad = int(r["age_at_election"]) + ex

        rec.update({
            "reference_population": "Sweden_HMD_cohort_extended",
            "ex_remaining_sweden": ex,
            "cohort_survival_sweden": surv,
            "cohort_qx_sweden": qx,
            "expected_age_at_death_sweden": expected_aad,
            "sweden_mortality_source": src,
            "sweden_metric_na_reason": reason,
            "in_sweden_sample": reason is None and (ex is not None or qx is not None),
        })
        rows.append(rec)

    out = pd.DataFrame(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT, index=False)
    out.to_csv(OUT_CSV, index=False)

    sample = out[out["in_sweden_sample"]]
    summary = {
        "n_presidents": len(out),
        "n_sweden_sample": len(sample),
        "birth_year_range": [
            int(out.birth_year.min()) if out.birth_year.notna().any() else None,
            int(out.birth_year.max()) if out.birth_year.notna().any() else None,
        ],
        "election_year_range": [
            int(out.election_year.min()) if out.election_year.notna().any() else None,
            int(out.election_year.max()) if out.election_year.notna().any() else None,
        ],
        "sources": sample["sweden_mortality_source"].value_counts().to_dict() if len(sample) else {},
        "na_reasons": {
            ("ok" if (k is None or (isinstance(k, float) and pd.isna(k))) else str(k)): int(v)
            for k, v in out["sweden_metric_na_reason"].value_counts(dropna=False).items()
        },
        "mean_age": float(sample["age_at_election"].mean()) if len(sample) else None,
        "mean_ex_sweden": float(sample["ex_remaining_sweden"].mean()) if len(sample) else None,
        "out": str(OUT),
        "out_csv": str(OUT_CSV),
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(f"Wrote {OUT} (Sweden sample n={len(sample)} / {len(out)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

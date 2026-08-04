#!/usr/bin/env python3
"""Merge all senators with Sweden HMD cohort mortality (incl. period/forecast fill).

Open cohorts are completed with:
  - period Lexis q(x) when calendar year ≤ last HMD period year
  - held-forward latest period age schedule for future years (forecast)

`forecast_share_6yr` = share of the 6 one-year steps in a Senate term that are
not from observed Sweden cohort rates (period fill or held-forward forecast).
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from _hmd_sweden import (
    HMD_ROOT,
    extend_cohorts_with_forecasts,
    lookup_sweden_metrics,
    p_die_within_years_tracked,
)

PROJECT = Path(__file__).resolve().parents[2]
INTER = PROJECT / "data/intermediate"
PANEL = INTER / "senators_panel.parquet"
OUT = INTER / "senators_sweden_mortality.parquet"
OUT_CSV = PROJECT / "outputs/tables/senators_sweden_mortality.csv"
OUT_JSON = PROJECT / "outputs/12_senators_sweden_metrics.json"
TERM_YEARS = 6.0


def log(msg: str) -> None:
    print(f"[12_sen_sweden] {msg}", flush=True)


def ensure_extended_sweden(cohorts: set[int]) -> dict[str, pd.DataFrame]:
    if not HMD_ROOT.exists():
        raise FileNotFoundError(HMD_ROOT)
    out = {}
    for sex in ("male", "female"):
        path = INTER / f"hmd_sweden_cohort_{sex}_extended.parquet"
        log(f"building extended Sweden {sex} for {min(cohorts)}–{max(cohorts)}…")
        df = extend_cohorts_with_forecasts(sex, cohorts=cohorts, age_max=110)
        df.to_parquet(path, index=False)
        n_fc = int((df["qx_source"] == "forecast_held_forward").sum()) if len(df) else 0
        n_per = int((df["qx_source"] == "period_lexis").sum()) if len(df) else 0
        n_obs = int((df["qx_source"] == "observed_cohort").sum()) if len(df) else 0
        log(
            f"  {path.name}: {df.cohort.nunique()} cohorts, {len(df):,} rows "
            f"(obs={n_obs:,}, period={n_per:,}, forecast={n_fc:,})"
        )
        out[sex] = df
        # also refresh non-extended for other scripts
        df[["cohort", "age", "qx", "lx", "dx", "Lx", "Tx", "ex", "source"]].to_parquet(
            INTER / f"hmd_sweden_cohort_{sex}.parquet", index=False
        )
    return out


def main() -> int:
    if not PANEL.exists():
        log("ERROR: run 11_build_senators_panel.py first")
        return 1
    panel = pd.read_parquet(PANEL)
    cohorts = set(int(y) for y in panel["birth_year"].dropna().astype(int).unique())
    # pad for ages past seating
    cohorts |= set(range(min(cohorts) - 1, max(cohorts) + 2))
    log(f"senator birth cohorts: {min(cohorts)}–{max(cohorts)} (n={len(cohorts)})")
    sweden = ensure_extended_sweden(cohorts)

    rows = []
    for _, r in panel.iterrows():
        rec = r.to_dict()
        sex = r["sex_table"] if r.get("sex_table") in ("male", "female") else "male"
        reason = None
        ex = surv = qx = src = None
        expected_aad = None
        p6 = p4 = None
        fc6 = fc4 = None

        if pd.isna(r["birth_year"]) or pd.isna(r["age_at_election"]):
            reason = "missing_dates_or_age"
        else:
            age_i = int(r["age_at_election"])
            b_i = int(r["birth_year"])
            m = lookup_sweden_metrics(sweden[sex], b_i, age_i)
            ex, surv, qx, src = (
                m["ex_remaining"], m["cohort_survival"], m["cohort_qx"], m["sweden_source"]
            )
            if ex is None and qx is None:
                reason = "sweden_cohort_age_not_found"
            else:
                if ex is not None:
                    expected_aad = age_i + ex
                d4 = p_die_within_years_tracked(sweden[sex], b_i, age_i, 4.0)
                d6 = p_die_within_years_tracked(sweden[sex], b_i, age_i, TERM_YEARS)
                p4, p6 = d4["p_die"], d6["p_die"]
                fc4, fc6 = d4["forecast_share"], d6["forecast_share"]

        # seating-age qx source
        qx_src = None
        if reason is None and pd.notna(r["birth_year"]) and pd.notna(r["age_at_election"]):
            hit = sweden[sex][
                (sweden[sex]["cohort"] == int(r["birth_year"]))
                & (sweden[sex]["age"] == int(r["age_at_election"]))
            ]
            if len(hit):
                qx_src = str(hit.iloc[0]["qx_source"])

        rec.update({
            "reference_population": "Sweden_HMD_cohort_extended",
            "ex_remaining_sweden": ex,
            "ex_remaining_reliable": True if ex is not None else False,
            "cohort_survival_sweden": surv,
            "cohort_qx_sweden": qx,
            "cohort_qx_source": qx_src,
            "expected_age_at_death_sweden": expected_aad,
            "p_die_4yr_sweden": p4,
            "p_die_6yr_sweden": p6,
            "forecast_share_4yr": fc4,
            "forecast_share_6yr": fc6,
            "sweden_mortality_source": src,
            "sweden_metric_na_reason": reason,
            "in_sweden_sample": reason is None and p6 is not None,
        })
        rows.append(rec)

    out = pd.DataFrame(rows)
    INTER.mkdir(parents=True, exist_ok=True)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT, index=False)
    out.to_csv(OUT_CSV, index=False)

    sample = out[out["in_sweden_sample"]]
    summary = {
        "n_terms": len(out),
        "n_sweden_sample": len(sample),
        "n_with_p_die_6yr": int(out["p_die_6yr_sweden"].notna().sum()),
        "mean_forecast_share_6yr": float(sample["forecast_share_6yr"].mean()) if len(sample) else None,
        "election_year_range": [
            int(out.election_year.min()),
            int(out.election_year.max()),
        ],
        "mean_age": float(sample["age_at_election"].mean()) if len(sample) else None,
        "mean_p_die_6yr": float(sample["p_die_6yr_sweden"].mean()) if len(sample) else None,
        "extension": (
            "Missing cohort ages filled with Sweden period Lexis q(x); "
            "years after last period year use held-forward latest period age schedule."
        ),
        "out": str(OUT),
        "out_csv": str(OUT_CSV),
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(
        f"Wrote {OUT} (p_die_6yr for {summary['n_with_p_die_6yr']}/{len(out)}; "
        f"mean forecast_share_6yr={summary['mean_forecast_share_6yr']:.3f})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

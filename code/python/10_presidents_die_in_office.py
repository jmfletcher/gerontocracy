#!/usr/bin/env python3
"""Likelihood each president dies during a term, using Sweden HMD cohort mortality.

Primary measure: P(die within 4 years | age at inauguration, Sweden birth cohort).
Secondary: P(die during actual spell) using years until next inauguration (else 4).

This is a counterfactual: Swedish male (sex-matched) cohort mortality applied to the
president's age and birth year — not US period mortality or president-specific risk.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from _hmd_sweden import p_die_within_years_tracked

PROJECT = Path(__file__).resolve().parents[2]
INTER = PROJECT / "data/intermediate"
SRC = INTER / "presidents_sweden_mortality.parquet"
SWE_M = INTER / "hmd_sweden_cohort_male_extended.parquet"
SWE_F = INTER / "hmd_sweden_cohort_female_extended.parquet"
# fallbacks if extended not built yet
SWE_M_FALLBACK = INTER / "hmd_sweden_cohort_male.parquet"
SWE_F_FALLBACK = INTER / "hmd_sweden_cohort_female.parquet"
OUT = INTER / "presidents_die_in_office_sweden.parquet"
OUT_CSV = PROJECT / "outputs/tables/presidents_die_in_office_sweden.csv"
FIG = PROJECT / "outputs/figures"
OUT_JSON = PROJECT / "outputs/10_presidents_die_in_office.json"

TERM_YEARS_DEFAULT = 4.0


def log(msg: str) -> None:
    print(f"[10_die_in_office] {msg}", flush=True)


def parse_date(s) -> datetime | None:
    if s is None or (isinstance(s, float) and pd.isna(s)):
        return None
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d")
    except ValueError:
        return None


def main() -> int:
    male_path = SWE_M if SWE_M.exists() else SWE_M_FALLBACK
    female_path = SWE_F if SWE_F.exists() else SWE_F_FALLBACK
    if not SRC.exists() or not male_path.exists():
        log("ERROR: run 07–08 first (prefer extended Sweden tables from 08/12)")
        return 1

    df = pd.read_parquet(SRC).sort_values("election_or_start_date").reset_index(drop=True)
    sweden = {
        "male": pd.read_parquet(male_path),
        "female": pd.read_parquet(female_path) if female_path.exists() else pd.read_parquet(male_path),
    }
    log(f"Sweden tables: male={male_path.name}, female={female_path.name}")

    starts = [parse_date(s) for s in df["election_or_start_date"]]
    term_years = []
    for i, start in enumerate(starts):
        if start is None:
            term_years.append(TERM_YEARS_DEFAULT)
            continue
        # years until next presidential start (this spell); else full 4-year term
        nxt = None
        for j in range(i + 1, len(starts)):
            if starts[j] is not None and starts[j] > start:
                nxt = starts[j]
                break
        if nxt is None:
            term_years.append(TERM_YEARS_DEFAULT)
        else:
            term_years.append(max((nxt - start).days / 365.25, 0.01))

    rows = []
    for i, r in df.iterrows():
        sex = r["sex_table"] if r.get("sex_table") in ("male", "female") else "male"
        swe = sweden[sex]
        age = r["age_at_election"]
        byear = r["birth_year"]
        t_spell = term_years[i]

        if pd.notna(age) and pd.notna(byear):
            p4 = p_die_within_years_tracked(swe, int(byear), int(age), TERM_YEARS_DEFAULT)
            pt = p_die_within_years_tracked(swe, int(byear), int(age), t_spell)
        else:
            p4 = {"p_die": None, "p_survive": None, "method": None, "years": TERM_YEARS_DEFAULT, "forecast_share": None}
            pt = {"p_die": None, "p_survive": None, "method": None, "years": t_spell, "forecast_share": None}

        rec = r.to_dict()
        rec.update({
            "term_years_spell": t_spell,
            "p_die_4yr_sweden": p4["p_die"],
            "p_survive_4yr_sweden": p4["p_survive"],
            "p_die_4yr_method": p4["method"],
            "forecast_share_4yr": p4.get("forecast_share"),
            "p_die_spell_sweden": pt["p_die"],
            "p_survive_spell_sweden": pt["p_survive"],
            "p_die_spell_method": pt["method"],
            # one-year risk already in cohort_qx_sweden; alias for clarity
            "p_die_1yr_sweden": r.get("cohort_qx_sweden"),
        })
        rows.append(rec)

    out = pd.DataFrame(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT, index=False)
    # compact table for reading
    cols = [
        "person", "election_year", "age_at_election", "birth_year",
        "p_die_1yr_sweden", "p_die_4yr_sweden", "p_die_spell_sweden",
        "term_years_spell", "ex_remaining_sweden", "sweden_mortality_source",
    ]
    out[cols].to_csv(OUT_CSV, index=False)

    sample = out[out["p_die_4yr_sweden"].notna()].copy()

    # --- figure: 4-year die-in-office probability ---
    fig, ax = plt.subplots(figsize=(11, 6))
    ax.scatter(sample["election_year"], sample["p_die_4yr_sweden"] * 100, s=40, color="darkred", zorder=3)
    label_years = {
        ("Bill Clinton", 1993), ("Bill Clinton", 1997),
        ("Donald Trump", 2017), ("Donald Trump", 2025),
        ("Joe Biden", 2021), ("Ronald Reagan", 1981), ("Ronald Reagan", 1985),
        ("Barack Obama", 2009), ("Barack Obama", 2013),
        ("William Henry Harrison", 1841), ("Andrew Jackson", 1829),
        ("James Madison", 1809), ("Abraham Lincoln", 1861),
        ("Franklin D. Roosevelt", 1933),
    }
    for _, r in sample.iterrows():
        key = (r["person"], int(r["election_year"]))
        if key not in label_years and r["election_year"] < 1980:
            continue
        if key not in label_years and r["election_year"] >= 1980:
            # still label other recent presidents once
            if r["person"] not in {"George H. W. Bush", "George W. Bush", "Jimmy Carter"}:
                continue
        label = str(r["person"]).split()[-1]
        # disambiguate multi-term labels
        n_terms = (sample["person"] == r["person"]).sum()
        if n_terms > 1:
            label = f"{label} {int(r['election_year'])}"
        ax.annotate(
            label,
            (r["election_year"], r["p_die_4yr_sweden"] * 100),
            textcoords="offset points",
            xytext=(3, 3),
            fontsize=7,
        )
    x = sample["election_year"].astype(float).values
    y = (sample["p_die_4yr_sweden"] * 100).astype(float).values
    if len(x) >= 3:
        b, a = np.polyfit(x, y, 1)
        xs = np.array([x.min(), x.max()])
        ax.plot(xs, a + b * xs, color="steelblue", linewidth=2, label=f"slope={b:.4g} pp/yr")
        ax.legend()
    ax.set_xlabel("Inauguration year")
    ax.set_ylabel("P(die within 4 years) under Sweden cohort mortality (%)")
    ax.set_title("Counterfactual: chance of dying during a 4-year term (Sweden HMD cohort)")
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    p_fig = FIG / "presidents_p_die_4yr_sweden.png"
    fig.savefig(p_fig, dpi=150)
    plt.close(fig)

    # --- same figure with ALL president names labeled (rotated labels at points) ---
    fig, ax = plt.subplots(figsize=(18, 8))
    ordered = sample.sort_values("election_year").reset_index(drop=True)
    ax.scatter(
        ordered["election_year"], ordered["p_die_4yr_sweden"] * 100,
        s=32, color="darkred", zorder=3,
    )
    x = ordered["election_year"].astype(float).values
    y = (ordered["p_die_4yr_sweden"] * 100).astype(float).values
    if len(x) >= 3:
        b, a = np.polyfit(x, y, 1)
        xs = np.array([x.min(), x.max()])
        ax.plot(xs, a + b * xs, color="steelblue", linewidth=2, label=f"slope={b:.4g} pp/yr")
        ax.legend(loc="upper right")

    # Stagger vertical offset in a repeating pattern so nearby labels don't stack
    stagger = [8, 18, 28, 14, 24, 34]
    for i, r in ordered.iterrows():
        last = str(r["person"]).split()[-1]
        n_terms = int((ordered["person"] == r["person"]).sum())
        label = f"{last} {int(r['election_year'])}" if n_terms > 1 else last
        dy = stagger[i % len(stagger)]
        ax.annotate(
            label,
            (r["election_year"], r["p_die_4yr_sweden"] * 100),
            textcoords="offset points",
            xytext=(2, dy),
            fontsize=6,
            rotation=55,
            rotation_mode="anchor",
            ha="left",
            va="bottom",
            color="0.15",
            clip_on=False,
        )
    ymin, ymax = float(np.nanmin(y)), float(np.nanmax(y))
    ax.set_ylim(ymin - 1.0, ymax + 7.0)
    ax.set_xlabel("Inauguration year")
    ax.set_ylabel("P(die within 4 years) under Sweden cohort mortality (%)")
    ax.set_title(
        "Counterfactual: chance of dying during a 4-year term (Sweden HMD cohort)\n"
        "All presidential inaugurations labeled"
    )
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    p_fig_all = FIG / "presidents_p_die_4yr_sweden_all_names.png"
    fig.savefig(p_fig_all, dpi=220, bbox_inches="tight")
    plt.close(fig)

    # --- comparison panel: 1yr qx vs 4yr p_die ---
    fig, axes = plt.subplots(1, 2, figsize=(12, 5), sharex=True)
    axes[0].scatter(sample["election_year"], sample["p_die_1yr_sweden"] * 100, s=36, color="steelblue")
    axes[0].set_title("Sweden cohort q(x): P(die in first year)")
    axes[0].set_ylabel("Probability (%)")
    axes[0].set_xlabel("Inauguration year")
    axes[0].grid(True, alpha=0.25)
    axes[1].scatter(sample["election_year"], sample["p_die_4yr_sweden"] * 100, s=36, color="darkred")
    axes[1].set_title("P(die within 4-year term)")
    axes[1].set_ylabel("Probability (%)")
    axes[1].set_xlabel("Inauguration year")
    axes[1].grid(True, alpha=0.25)
    for ax in axes:
        for _, r in sample.iterrows():
            if r["person"] in {"Joe Biden", "Ronald Reagan", "James Madison", "Andrew Jackson", "Barack Obama"}:
                ycol = "p_die_1yr_sweden" if ax is axes[0] else "p_die_4yr_sweden"
                ax.annotate(
                    str(r["person"]).split()[-1],
                    (r["election_year"], r[ycol] * 100),
                    textcoords="offset points",
                    xytext=(3, 3),
                    fontsize=7,
                )
    fig.suptitle("US Presidents — Sweden HMD cohort mortality risks at inauguration", y=1.02)
    fig.tight_layout()
    p_fig2 = FIG / "presidents_p_die_1yr_vs_4yr_sweden.png"
    fig.savefig(p_fig2, dpi=150, bbox_inches="tight")
    plt.close(fig)

    # highlight comparisons
    def row(name, year=None):
        sub = sample[sample["person"] == name]
        if year is not None:
            sub = sub[sub["election_year"] == year]
        return sub.iloc[0] if len(sub) else None

    highlights = {}
    for name, year in [
        ("Joe Biden", 2021),
        ("Ronald Reagan", 1981),
        ("Ronald Reagan", 1985),
        ("Bill Clinton", 1993),
        ("Bill Clinton", 1997),
        ("Donald Trump", 2017),
        ("Donald Trump", 2025),
        ("James Madison", 1809),
        ("Andrew Jackson", 1829),
        ("Barack Obama", 2009),
        ("Barack Obama", 2013),
        ("William Henry Harrison", 1841),
    ]:
        r = row(name, year)
        if r is not None:
            highlights[f"{name}_{year}"] = {
                "age": float(r["age_at_election"]),
                "p_die_1yr_pct": round(100 * float(r["p_die_1yr_sweden"]), 2),
                "p_die_4yr_pct": round(100 * float(r["p_die_4yr_sweden"]), 2),
                "ex_remaining": round(float(r["ex_remaining_sweden"]), 2) if pd.notna(r["ex_remaining_sweden"]) else None,
            }

    summary = {
        "n": len(sample),
        "measure": (
            "p_die_4yr_sweden = 1 - l(x+4)/l(x) under Sweden HMD cohort life table "
            "for the president's birth cohort and inauguration age x"
        ),
        "interpretation_note": (
            "Counterfactual Swedish cohort mortality — not the historical US probability "
            "a given president would die in office."
        ),
        "mean_p_die_4yr_pct": float(100 * sample["p_die_4yr_sweden"].mean()),
        "highlights": highlights,
        "figures": [str(p_fig), str(p_fig_all), str(p_fig2)],
        "table": str(OUT_CSV),
        "out": str(OUT),
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(f"Wrote {OUT_CSV} (n={len(sample)})")
    for k, v in highlights.items():
        log(f"  {k}: age={v['age']}, P(1yr)={v['p_die_1yr_pct']}%, P(4yr)={v['p_die_4yr_pct']}%, ex={v['ex_remaining']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

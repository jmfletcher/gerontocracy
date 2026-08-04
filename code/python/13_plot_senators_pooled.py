#!/usr/bin/env python3
"""Senators-only figures: metrics pooled (mean) by election year."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parents[2]
SRC = PROJECT / "data/intermediate/senators_sweden_mortality.parquet"
FIG = PROJECT / "outputs/figures"
TAB = PROJECT / "outputs/tables"
OUT_JSON = PROJECT / "outputs/13_plot_senators_pooled.json"

METRICS = [
    ("age_at_election", "Mean absolute age at seating"),
    ("ex_remaining_sweden", "Mean remaining Sweden cohort LE e(x)"),
    ("cohort_survival_sweden", "Mean Sweden cohort survival l(x)/l(0)"),
    ("cohort_qx_sweden", "Mean Sweden cohort q(x)"),
    ("p_die_6yr_sweden", "Mean P(die within 6-year Senate term)"),
]


def log(msg: str) -> None:
    print(f"[13_plot_senators] {msg}", flush=True)


def ols_slope(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    if len(x) < 3:
        return float("nan"), float("nan")
    b, a = np.polyfit(x, y, 1)
    return float(b), float(a)


def main() -> int:
    if not SRC.exists():
        log("ERROR: run 12_senators_sweden_metrics.py first")
        return 1
    df = pd.read_parquet(SRC)
    sample = df[df["in_sweden_sample"] & df["age_at_election"].notna()].copy()
    if sample.empty:
        log("ERROR: empty sample")
        return 1

    FIG.mkdir(parents=True, exist_ok=True)
    TAB.mkdir(parents=True, exist_ok=True)

    # Pool by election year
    def year_means(frame: pd.DataFrame) -> pd.DataFrame:
        rows = []
        for yr, g in frame.groupby("election_year"):
            gre = g[g["ex_remaining_sweden"].notna()]
            gp6 = g[g["p_die_6yr_sweden"].notna()]
            gp4 = g[g["p_die_4yr_sweden"].notna()]
            rows.append({
                "election_year": yr,
                "n": len(g),
                "n_ex": len(gre),
                "n_p_die_6yr": len(gp6),
                "n_p_die_4yr": len(gp4),
                "age_at_election": g["age_at_election"].mean(),
                "age_median": g["age_at_election"].median(),
                "ex_remaining_sweden": gre["ex_remaining_sweden"].mean() if len(gre) else np.nan,
                "cohort_survival_sweden": g["cohort_survival_sweden"].mean(),
                "cohort_qx_sweden": g["cohort_qx_sweden"].mean(),
                "p_die_4yr_sweden": gp4["p_die_4yr_sweden"].mean() if len(gp4) else np.nan,
                "p_die_6yr_sweden": gp6["p_die_6yr_sweden"].mean() if len(gp6) else np.nan,
                "forecast_share_6yr": gp6["forecast_share_6yr"].mean() if len(gp6) and "forecast_share_6yr" in gp6 else np.nan,
                "forecast_share_4yr": gp4["forecast_share_4yr"].mean() if len(gp4) and "forecast_share_4yr" in gp4 else np.nan,
            })
        return pd.DataFrame(rows)

    agg = year_means(sample)
    # require at least a few senators for a stable year mean
    agg_plot = agg[agg["n"] >= 3].copy()
    pooled_path = TAB / "senators_pooled_by_election_year.csv"
    agg.to_csv(pooled_path, index=False)

    # Decade means too
    sample = sample.copy()
    sample["decade"] = (sample["election_year"] // 10) * 10
    decade_rows = []
    for dec, g in sample.groupby("decade"):
        gre = g[g["ex_remaining_sweden"].notna()]
        decade_rows.append({
            "decade": dec,
            "n": len(g),
            "n_ex": len(gre),
            "age_at_election": g["age_at_election"].mean(),
            "ex_remaining_sweden": gre["ex_remaining_sweden"].mean() if len(gre) else np.nan,
            "cohort_survival_sweden": g["cohort_survival_sweden"].mean(),
            "cohort_qx_sweden": g["cohort_qx_sweden"].mean(),
            "p_die_6yr_sweden": g["p_die_6yr_sweden"].mean(),
        })
    decade = pd.DataFrame(decade_rows)
    decade.to_csv(TAB / "senators_pooled_by_decade.csv", index=False)

    # Slopes on yearly means (skip NA years per metric)
    slope_rows = []
    for col, label in METRICS:
        sub = agg_plot[["election_year", col]].dropna()
        x = sub["election_year"].astype(float).values
        y = sub[col].astype(float).values
        b, a = ols_slope(x, y)
        slope_rows.append({
            "metric": col,
            "label": label,
            "n_years": len(sub),
            "slope_per_year": b,
            "intercept": a,
            "mean": float(np.nanmean(y)) if len(y) else None,
        })
    slopes = pd.DataFrame(slope_rows)
    slopes.to_csv(TAB / "senators_pooled_trend_slopes.csv", index=False)

    # --- 2x2 main panels (age, ex, survival, qx) ---
    main_metrics = METRICS[:4]
    fig, axes = plt.subplots(2, 2, figsize=(12, 9), sharex=True)
    axes = axes.ravel()
    for ax, (col, label) in zip(axes, main_metrics):
        sub = agg_plot[["election_year", col]].dropna()
        y = sub[col].astype(float)
        plot_y = y * 100 if col == "cohort_qx_sweden" else y
        ax.plot(sub["election_year"], plot_y, color="steelblue", linewidth=1.2, alpha=0.9)
        ax.scatter(sub["election_year"], plot_y, s=10, color="steelblue", alpha=0.6)
        xv = sub["election_year"].astype(float).values
        yv = plot_y.astype(float).values
        if len(xv) >= 3:
            b, a = ols_slope(xv, yv)
            xs = np.array([xv.min(), xv.max()])
            ax.plot(xs, a + b * xs, color="firebrick", linewidth=2,
                    label=f"slope={b:.4g}/yr")
            ax.legend(fontsize=8)
        title = label
        if col == "cohort_qx_sweden":
            title = "Mean Sweden cohort q(x) (%)"
        if col == "ex_remaining_sweden":
            title = "Mean remaining Sweden LE e(x)\n(open cohorts with short horizons omitted)"
        ax.set_title(title)
        ax.set_xlabel("Election year")
        ax.grid(True, alpha=0.25)
    fig.suptitle(
        "US Senators pooled by election year — Sweden HMD cohort reference",
        y=1.01,
    )
    fig.tight_layout()
    p1 = FIG / "senators_pooled_absolute_vs_relative.png"
    fig.savefig(p1, dpi=150, bbox_inches="tight")
    plt.close(fig)

    # --- die-in-term figure (color = share of term-years using period/forecast fill) ---
    fig, ax = plt.subplots(figsize=(11, 5.5))
    cols6 = ["election_year", "p_die_6yr_sweden", "forecast_share_6yr", "n_p_die_6yr"]
    sub6 = agg_plot[cols6].dropna(subset=["p_die_6yr_sweden"]).copy()
    ax.plot(
        sub6["election_year"], sub6["p_die_6yr_sweden"] * 100,
        color="0.75", linewidth=1.0, zorder=1,
    )
    fc = sub6["forecast_share_6yr"].fillna(0.0).astype(float)
    sc = ax.scatter(
        sub6["election_year"],
        sub6["p_die_6yr_sweden"] * 100,
        c=fc,
        cmap="YlOrRd",
        vmin=0.0,
        vmax=1.0,
        s=28,
        edgecolors="0.3",
        linewidths=0.3,
        zorder=3,
    )
    cbar = fig.colorbar(sc, ax=ax, pad=0.02)
    cbar.set_label("Share of 6 term-years not from observed\nSweden cohort rates (period/forecast)")
    xv = sub6["election_year"].astype(float).values
    yv = (sub6["p_die_6yr_sweden"] * 100).astype(float).values
    if len(xv) >= 3:
        b, a = ols_slope(xv, yv)
        xs = np.array([xv.min(), xv.max()])
        ax.plot(xs, a + b * xs, color="steelblue", linewidth=2,
                label=f"slope={b:.4g} pp/yr", zorder=2)
        ax.legend(loc="upper right")
    ax.set_xlabel("Election year")
    ax.set_ylabel("Mean P(die within 6-year term) (%)")
    ax.set_title(
        "US Senators — P(die in 6-year term) under Sweden cohort + forecast fill\n"
        "(dot color = mean forecast/period share across senators)"
    )
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    p2 = FIG / "senators_pooled_p_die_6yr_sweden.png"
    fig.savefig(p2, dpi=150)
    plt.close(fig)

    # --- decade bars / lines for age vs remaining LE ---
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    axes[0].plot(decade["decade"], decade["age_at_election"], marker="o", color="steelblue")
    axes[0].set_title("Mean age at seating")
    axes[0].set_xlabel("Decade")
    axes[0].grid(True, alpha=0.25)
    dec_ex = decade.dropna(subset=["ex_remaining_sweden"])
    axes[1].plot(dec_ex["decade"], dec_ex["ex_remaining_sweden"], marker="o", color="darkgreen")
    axes[1].set_title("Mean remaining Sweden LE e(x)\n(open short-horizon cohorts omitted)")
    axes[1].set_xlabel("Decade")
    axes[1].grid(True, alpha=0.25)
    fig.suptitle("US Senators by decade (Sweden HMD cohort reference)", y=1.02)
    fig.tight_layout()
    p3 = FIG / "senators_decade_age_vs_ex.png"
    fig.savefig(p3, dpi=150, bbox_inches="tight")
    plt.close(fig)

    # --- sample size by year ---
    fig, ax = plt.subplots(figsize=(11, 4))
    ax.bar(agg["election_year"], agg["n"], width=0.8, color="gray", alpha=0.8)
    ax.set_xlabel("Election year")
    ax.set_ylabel("N senator term starts")
    ax.set_title("Coverage: senator terms per inferred election year")
    fig.tight_layout()
    p4 = FIG / "senators_n_by_election_year.png"
    fig.savefig(p4, dpi=150)
    plt.close(fig)

    summary = {
        "n_terms_sweden": len(sample),
        "n_election_years_plotted": len(agg_plot),
        "election_year_range": [
            int(agg_plot.election_year.min()),
            int(agg_plot.election_year.max()),
        ],
        "slopes": slope_rows,
        "figures": [str(p1), str(p2), str(p3), str(p4)],
        "pooled_table": str(pooled_path),
        "min_n_per_year_for_plot": 3,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(f"Wrote figures; years plotted={len(agg_plot)}")
    for s in slope_rows:
        log(f"  {s['metric']}: slope={s['slope_per_year']:.5g} (n_years={s['n_years']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

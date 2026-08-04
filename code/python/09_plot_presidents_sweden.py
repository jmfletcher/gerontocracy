#!/usr/bin/env python3
"""President-only figures vs Sweden HMD cohort mortality reference."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parents[2]
SRC = PROJECT / "data/intermediate/presidents_sweden_mortality.parquet"
FIG = PROJECT / "outputs/figures"
TAB = PROJECT / "outputs/tables"
OUT_JSON = PROJECT / "outputs/09_plot_presidents_sweden.json"

METRICS = [
    ("age_at_election", "Absolute age at start"),
    ("ex_remaining_sweden", "Remaining Sweden cohort LE e(x)"),
    ("cohort_survival_sweden", "Sweden cohort survival l(x)/l(0)"),
    ("cohort_qx_sweden", "Sweden cohort q(x) at start age"),
]


def log(msg: str) -> None:
    print(f"[09_plot_pres_sweden] {msg}", flush=True)


def ols_slope(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    if len(x) < 3:
        return float("nan"), float("nan")
    b, a = np.polyfit(x, y, 1)
    return float(b), float(a)


def short_label(name: str) -> str:
    parts = str(name).replace(".", "").split()
    if len(parts) == 1:
        return parts[0]
    # Keep distinctive last names; initials for common cases
    return parts[-1]


def main() -> int:
    if not SRC.exists():
        log(f"ERROR: missing {SRC} — run 08_presidents_sweden_metrics.py")
        return 1
    df = pd.read_parquet(SRC).sort_values("election_year")
    # Plot all presidents with age; metrics may be NA for missing Sweden cells
    sample = df[df["age_at_election"].notna()].copy()
    if sample.empty:
        log("ERROR: no presidents with ages")
        return 1

    FIG.mkdir(parents=True, exist_ok=True)
    TAB.mkdir(parents=True, exist_ok=True)

    # --- slopes ---
    slope_rows = []
    x_all = sample["election_year"].astype(float).values
    for col, label in METRICS:
        y = sample[col].astype(float).values
        mask = np.isfinite(x_all) & np.isfinite(y)
        b, a = ols_slope(x_all[mask], y[mask])
        slope_rows.append({
            "metric": col,
            "label": label,
            "n": int(mask.sum()),
            "slope_per_year": b,
            "intercept": a,
            "year_min": int(np.nanmin(x_all[mask])) if mask.any() else None,
            "year_max": int(np.nanmax(x_all[mask])) if mask.any() else None,
            "mean": float(np.nanmean(y[mask])) if mask.any() else None,
        })
    slopes = pd.DataFrame(slope_rows)
    slopes_path = TAB / "presidents_sweden_trend_slopes.csv"
    slopes.to_csv(slopes_path, index=False)

    # --- 2x2 panels, each president as a point ---
    fig, axes = plt.subplots(2, 2, figsize=(12, 9), sharex=True)
    axes = axes.ravel()
    for ax, (col, label) in zip(axes, METRICS):
        y = sample[col].astype(float)
        x = sample["election_year"].astype(float)
        ok = y.notna() & x.notna()
        ax.scatter(x[ok], y[ok], s=36, color="steelblue", zorder=3)
        # light labels for readability (every other + extremes)
        labeled = sample.loc[ok].reset_index(drop=True)
        for i, r in labeled.iterrows():
            if i % 3 != 0 and r["person"] not in {
                "George Washington", "Abraham Lincoln", "Franklin D. Roosevelt",
                "Ronald Reagan", "Joe Biden", "Donald Trump", "Barack Obama",
            }:
                continue
            ax.annotate(
                short_label(r["person"]),
                (r["election_year"], r[col]),
                textcoords="offset points",
                xytext=(3, 3),
                fontsize=6,
                alpha=0.85,
            )
        if ok.sum() >= 3:
            b, a = ols_slope(x[ok].values, y[ok].values)
            xs = np.array([x[ok].min(), x[ok].max()])
            ax.plot(xs, a + b * xs, color="firebrick", linewidth=1.8,
                    label=f"slope={b:.4g}/yr")
            ax.legend(fontsize=8, loc="best")
        ax.set_title(label)
        ax.set_xlabel("Inauguration year")
        ax.grid(True, alpha=0.25)
    fig.suptitle(
        "US Presidents vs Sweden HMD cohort mortality reference",
        y=1.01,
    )
    fig.tight_layout()
    p_panels = FIG / "presidents_sweden_absolute_vs_relative.png"
    fig.savefig(p_panels, dpi=150, bbox_inches="tight")
    plt.close(fig)

    # --- single figure: age with names ---
    fig, ax = plt.subplots(figsize=(11, 6))
    ax.scatter(sample["election_year"], sample["age_at_election"], s=40, color="steelblue")
    for _, r in sample.iterrows():
        ax.annotate(
            short_label(r["person"]),
            (r["election_year"], r["age_at_election"]),
            textcoords="offset points",
            xytext=(4, 2),
            fontsize=6.5,
            alpha=0.9,
        )
    x = sample["election_year"].astype(float).values
    y = sample["age_at_election"].astype(float).values
    b, a = ols_slope(x, y)
    xs = np.array([x.min(), x.max()])
    ax.plot(xs, a + b * xs, color="firebrick", linewidth=2, label=f"slope={b:.3g}/yr")
    ax.set_xlabel("Inauguration year")
    ax.set_ylabel("Age at inauguration")
    ax.set_title("Absolute age of US Presidents at start of term")
    ax.legend()
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    p_age = FIG / "presidents_absolute_age.png"
    fig.savefig(p_age, dpi=150)
    plt.close(fig)

    # --- relative metrics only (3 panels) for Sweden ---
    rel = METRICS[1:]
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.5), sharex=True)
    for ax, (col, label) in zip(axes, rel):
        y = sample[col].astype(float)
        x = sample["election_year"].astype(float)
        ok = y.notna() & x.notna()
        ax.scatter(x[ok], y[ok], s=36, color="darkgreen", zorder=3)
        if ok.sum() >= 3:
            b, a = ols_slope(x[ok].values, y[ok].values)
            xs = np.array([x[ok].min(), x[ok].max()])
            ax.plot(xs, a + b * xs, color="firebrick", linewidth=1.8,
                    label=f"slope={b:.4g}/yr")
            ax.legend(fontsize=8)
        # label recent / notable
        for _, r in sample.loc[ok].iterrows():
            if r["election_year"] >= 1980 or r["person"] in {
                "Franklin D. Roosevelt", "Abraham Lincoln", "Theodore Roosevelt",
            }:
                ax.annotate(
                    short_label(r["person"]),
                    (r["election_year"], r[col]),
                    textcoords="offset points",
                    xytext=(3, 3),
                    fontsize=6,
                )
        ax.set_title(label)
        ax.set_xlabel("Inauguration year")
        ax.grid(True, alpha=0.25)
    fig.suptitle("Relative age of US Presidents (Sweden HMD cohort reference)", y=1.03)
    fig.tight_layout()
    p_rel = FIG / "presidents_sweden_relative_metrics.png"
    fig.savefig(p_rel, dpi=150, bbox_inches="tight")
    plt.close(fig)

    summary = {
        "n_plotted": len(sample),
        "n_with_sweden_ex": int(sample["ex_remaining_sweden"].notna().sum()),
        "n_with_sweden_qx": int(sample["cohort_qx_sweden"].notna().sum()),
        "figures": [str(p_panels), str(p_age), str(p_rel)],
        "slopes_table": str(slopes_path),
        "slopes": slopes.to_dict(orient="records"),
        "reference": "Sweden HMD cohort (mltcoh_1x1; cMx_1x1 life table when mltcoh ends)",
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(f"Wrote figures to {FIG}")
    for row in slope_rows:
        log(f"  {row['metric']}: slope={row['slope_per_year']:.5g} (n={row['n']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

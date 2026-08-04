#!/usr/bin/env python3
"""Figures and trend slopes: absolute age vs relative mortality metrics."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parents[2]
SRC = PROJECT / "data/intermediate/leaders_with_mortality.parquet"
FIG = PROJECT / "outputs/figures"
TAB = PROJECT / "outputs/tables"
OUT_JSON = PROJECT / "outputs/06_plot_absolute_vs_relative.json"

METRICS = [
    ("age_at_election", "Absolute age at start"),
    ("ex_remaining", "Remaining cohort LE e(x)"),
    ("cohort_survival", "Cohort survival l(x)/l(0)"),
    ("period_qx", "Period q(x) in start year"),
]


def log(msg: str) -> None:
    print(f"[06_plot] {msg}", flush=True)


def ols_slope(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Return slope and intercept for y = a + b x."""
    if len(x) < 3:
        return float("nan"), float("nan")
    b, a = np.polyfit(x, y, 1)
    return float(b), float(a)


def main() -> int:
    if not SRC.exists():
        log(f"ERROR: missing {SRC}")
        return 1
    df = pd.read_parquet(SRC)
    sample = df[df["in_ssa_analysis_sample"]].copy()
    if sample.empty:
        log("ERROR: empty SSA analysis sample")
        return 1

    FIG.mkdir(parents=True, exist_ok=True)
    TAB.mkdir(parents=True, exist_ok=True)

    # --- trend slopes table ---
    slope_rows = []
    offices = ["pooled"] + sorted(sample["office"].unique())
    for office in offices:
        sub = sample if office == "pooled" else sample[sample["office"] == office]
        x = sub["election_year"].astype(float).values
        for col, label in METRICS:
            y = sub[col].astype(float).values
            mask = np.isfinite(x) & np.isfinite(y)
            b, a = ols_slope(x[mask], y[mask])
            slope_rows.append({
                "office": office,
                "metric": col,
                "label": label,
                "n": int(mask.sum()),
                "slope_per_year": b,
                "intercept": a,
                "year_min": int(np.nanmin(x[mask])) if mask.any() else None,
                "year_max": int(np.nanmax(x[mask])) if mask.any() else None,
                "mean": float(np.nanmean(y[mask])) if mask.any() else None,
            })
    slopes = pd.DataFrame(slope_rows)
    slopes_path = TAB / "trend_slopes.csv"
    slopes.to_csv(slopes_path, index=False)

    # --- figure 1: absolute age over time by office ---
    fig, ax = plt.subplots(figsize=(10, 6))
    for office, g in sample.groupby("office"):
        g = g.sort_values("election_year")
        ax.scatter(g["election_year"], g["age_at_election"], s=18, alpha=0.7, label=office)
        if len(g) >= 3:
            b, a = ols_slope(g["election_year"].values.astype(float),
                             g["age_at_election"].values.astype(float))
            xs = np.array([g["election_year"].min(), g["election_year"].max()], dtype=float)
            ax.plot(xs, a + b * xs, linewidth=1)
    ax.set_xlabel("Start year")
    ax.set_ylabel("Age at start")
    ax.set_title("Absolute age of US leadership at assumption of office")
    ax.legend(fontsize=7, loc="best", ncol=2)
    fig.tight_layout()
    p1 = FIG / "absolute_age_by_office.png"
    fig.savefig(p1, dpi=150)
    plt.close(fig)

    # --- figure 2: parallel panels ---
    fig, axes = plt.subplots(2, 2, figsize=(11, 8), sharex=True)
    axes = axes.ravel()
    pooled = sample.sort_values("election_year")
    for ax, (col, label) in zip(axes, METRICS):
        ax.scatter(pooled["election_year"], pooled[col], s=14, alpha=0.55, color="steelblue")
        x = pooled["election_year"].astype(float).values
        y = pooled[col].astype(float).values
        mask = np.isfinite(x) & np.isfinite(y)
        if mask.sum() >= 3:
            b, a = ols_slope(x[mask], y[mask])
            xs = np.array([x[mask].min(), x[mask].max()])
            ax.plot(xs, a + b * xs, color="firebrick", linewidth=2,
                    label=f"slope={b:.4g}/yr")
            ax.legend(fontsize=8)
        ax.set_title(label)
        ax.set_xlabel("Start year")
    fig.suptitle("Absolute vs relative age metrics (pooled core leadership, SSA sample)", y=1.01)
    fig.tight_layout()
    p2 = FIG / "absolute_vs_relative_panels.png"
    fig.savefig(p2, dpi=150, bbox_inches="tight")
    plt.close(fig)

    # --- figure 3: mean by decade ---
    sample = sample.copy()
    sample["decade"] = (sample["election_year"] // 10) * 10
    decade = sample.groupby("decade")[
        ["age_at_election", "ex_remaining", "cohort_survival", "period_qx"]
    ].mean().reset_index()
    decade.to_csv(TAB / "decade_means.csv", index=False)

    fig, axes = plt.subplots(2, 2, figsize=(11, 8), sharex=True)
    axes = axes.ravel()
    for ax, (col, label) in zip(axes, METRICS):
        ax.plot(decade["decade"], decade[col], marker="o")
        ax.set_title(label)
        ax.set_xlabel("Decade")
    fig.suptitle("Decade means — pooled core leadership", y=1.01)
    fig.tight_layout()
    p3 = FIG / "decade_means_panels.png"
    fig.savefig(p3, dpi=150, bbox_inches="tight")
    plt.close(fig)

    summary = {
        "n_sample": len(sample),
        "figures": [str(p1), str(p2), str(p3)],
        "slopes_table": str(slopes_path),
        "pooled_slopes": slopes[slopes.office == "pooled"][
            ["metric", "slope_per_year", "n"]
        ].to_dict(orient="records"),
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(f"Wrote figures to {FIG}")
    log(f"Pooled slopes: {summary['pooled_slopes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

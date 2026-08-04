#!/usr/bin/env python3
"""Congressional leadership: chamber-matched term mortality on one figure.

Two series:
  - Senate Maj/Min Leaders → P(die within 6 years)
  - House Speaker + Maj/Min Leaders → P(die within 2 years)

Sweden HMD cohort + period Lexis / held-forward forecast fill (same as senators).
Each series pooled by election/start year within chamber.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from _hmd_sweden import (
    extend_cohorts_with_forecasts,
    lookup_sweden_metrics,
    p_die_within_years_tracked,
)

PROJECT = Path(__file__).resolve().parents[2]
INTER = PROJECT / "data/intermediate"
PANEL = INTER / "leaders_panel.parquet"
OUT = INTER / "leadership_sweden_mortality.parquet"
OUT_CSV = PROJECT / "outputs/tables/leadership_sweden_mortality.csv"
POOLED_CSV = PROJECT / "outputs/tables/leadership_pooled_p_die_by_election_year.csv"
FIG = PROJECT / "outputs/figures"
OUT_JSON = PROJECT / "outputs/14_leadership_p_die_2yr_6yr.json"

LEADERSHIP_OFFICES = {
    "house_speaker",
    "senate_majority_leader",
    "senate_minority_leader",
    "house_majority_leader",
    "house_minority_leader",
}


def log(msg: str) -> None:
    print(f"[14_leadership] {msg}", flush=True)


def ols_slope(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    if len(x) < 3:
        return float("nan"), float("nan")
    b, a = np.polyfit(x, y, 1)
    return float(b), float(a)


def load_sweden(cohorts: set[int]) -> dict[str, pd.DataFrame]:
    out = {}
    for sex in ("male", "female"):
        path = INTER / f"hmd_sweden_cohort_{sex}_extended.parquet"
        if path.exists():
            df = pd.read_parquet(path)
            if cohorts.issubset(set(df["cohort"].unique())):
                out[sex] = df
                log(f"using existing extended Sweden {sex}")
                continue
        log(f"building extended Sweden {sex}…")
        df = extend_cohorts_with_forecasts(sex, cohorts=cohorts, age_max=110)
        df.to_parquet(path, index=False)
        out[sex] = df
    if "female" not in out:
        out["female"] = out["male"]
    return out


def main() -> int:
    if not PANEL.exists():
        log("ERROR: run 03–04 first")
        return 1
    panel = pd.read_parquet(PANEL)
    lead = panel[panel["office"].isin(LEADERSHIP_OFFICES)].copy()
    lead = lead[lead["age_at_election"].notna() & lead["birth_year"].notna()]
    if lead.empty:
        log("ERROR: no leadership rows with ages")
        return 1

    cohorts = set(int(y) for y in lead["birth_year"].astype(int).unique())
    cohorts |= set(range(min(cohorts) - 1, max(cohorts) + 2))
    sweden = load_sweden(cohorts)

    rows = []
    for _, r in lead.iterrows():
        sex = r["sex_table"] if r.get("sex_table") in ("male", "female") else "male"
        age_i = int(r["age_at_election"])
        b_i = int(r["birth_year"])
        m = lookup_sweden_metrics(sweden[sex], b_i, age_i)
        d2 = p_die_within_years_tracked(sweden[sex], b_i, age_i, 2.0)
        d6 = p_die_within_years_tracked(sweden[sex], b_i, age_i, 6.0)
        rec = r.to_dict()
        rec.update({
            "ex_remaining_sweden": m["ex_remaining"],
            "cohort_qx_sweden": m["cohort_qx"],
            "cohort_survival_sweden": m["cohort_survival"],
            "p_die_2yr_sweden": d2["p_die"],
            "p_die_6yr_sweden": d6["p_die"],
            "forecast_share_2yr": d2["forecast_share"],
            "forecast_share_6yr": d6["forecast_share"],
            "sweden_mortality_source": m["sweden_source"],
            "in_sweden_sample": d2["p_die"] is not None and d6["p_die"] is not None,
        })
        rows.append(rec)

    out = pd.DataFrame(rows)
    INTER.mkdir(parents=True, exist_ok=True)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT, index=False)
    out.to_csv(OUT_CSV, index=False)

    sample = out[out["in_sweden_sample"]].copy()
    log(f"leadership terms with Sweden metrics: {len(sample)} / {len(out)}")

    senate = sample[sample["office"].str.startswith("senate_")].copy()
    house = sample[~sample["office"].str.startswith("senate_")].copy()

    def _last_name(person: str) -> str:
        skip = {"jr", "jr.", "sr", "sr.", "ii", "iii", "iv", "v"}
        parts = [p for p in str(person).replace(",", " ").split() if p]
        while len(parts) > 1 and parts[-1].rstrip(".").lower() in skip:
            parts.pop()
        return parts[-1] if parts else str(person)

    def pool_chamber(df: pd.DataFrame, p_col: str, fc_col: str, min_n: int = 1) -> pd.DataFrame:
        rows = []
        for yr, g in df.groupby("election_year"):
            if len(g) < min_n:
                continue
            # unique last names in year order of appearance
            names = list(dict.fromkeys(_last_name(p) for p in g["person"]))
            label = "/".join(names)
            rows.append({
                "election_year": int(yr),
                "n": len(g),
                "mean_age": float(g["age_at_election"].mean()),
                "p_die": float(g[p_col].mean()),
                "forecast_share": float(g[fc_col].mean()),
                "label": label,
            })
        return pd.DataFrame(rows).sort_values("election_year")

    # Chamber-matched horizons: Senate → 6yr; House → 2yr
    sen_plot = pool_chamber(senate, "p_die_6yr_sweden", "forecast_share_6yr", min_n=1)
    house_plot = pool_chamber(house, "p_die_2yr_sweden", "forecast_share_2yr", min_n=1)

    pooled = pd.merge(
        sen_plot.rename(columns={
            "n": "n_senate", "mean_age": "mean_age_senate",
            "p_die": "senate_p_die_6yr", "forecast_share": "senate_forecast_share_6yr",
        }),
        house_plot.rename(columns={
            "n": "n_house", "mean_age": "mean_age_house",
            "p_die": "house_p_die_2yr", "forecast_share": "house_forecast_share_2yr",
        }),
        on="election_year",
        how="outer",
    ).sort_values("election_year")
    pooled.to_csv(POOLED_CSV, index=False)

    # --- main figure: Senate 6yr + House 2yr ---
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.plot(
        sen_plot["election_year"], sen_plot["p_die"] * 100,
        color="darkred", linewidth=1.4,
        label="Senate leadership — P(die within 6 years)", zorder=2,
    )
    sc = ax.scatter(
        sen_plot["election_year"], sen_plot["p_die"] * 100,
        c=sen_plot["forecast_share"].fillna(0),
        cmap="YlOrRd", vmin=0, vmax=1, s=36,
        edgecolors="darkred", linewidths=0.6, zorder=3,
    )
    ax.plot(
        house_plot["election_year"], house_plot["p_die"] * 100,
        color="steelblue", linewidth=1.4,
        label="House leadership — P(die within 2 years)", zorder=2,
    )
    ax.scatter(
        house_plot["election_year"], house_plot["p_die"] * 100,
        c=house_plot["forecast_share"].fillna(0),
        cmap="YlOrRd", vmin=0, vmax=1, s=36,
        edgecolors="steelblue", linewidths=0.6, zorder=3,
    )
    cbar = fig.colorbar(sc, ax=ax, pad=0.02)
    cbar.set_label("Share of term-years not from observed\nSweden cohort rates (period/forecast)")

    def annotate_ends(
        ax_obj,
        pdf: pd.DataFrame,
        color: str,
        y_col: str,
        *,
        y_scale: float = 1.0,
        n_each: int = 3,
        first_y_sign: int = 1,
        last_y_sign: int = 1,
    ) -> None:
        """Label first/last n_each year-points with last names."""
        if pdf.empty:
            return
        n = len(pdf)
        targets: list[tuple[int, str]] = (
            [(i, "first") for i in range(min(n_each, n))]
            + [(i, "last") for i in range(max(0, n - n_each), n)]
        )
        first_offsets = [(6, 10), (8, 20), (10, 30)]
        last_offsets = [(-6, 10), (-8, 20), (-10, 30)]
        fk = lk = 0
        seen: set[int] = set()
        for i, which in targets:
            if i in seen:
                continue
            seen.add(i)
            r = pdf.iloc[i]
            if which == "first":
                dx, dy0 = first_offsets[fk % len(first_offsets)]
                fk += 1
                y_sign = first_y_sign
                ha = "left"
            else:
                dx, dy0 = last_offsets[lk % len(last_offsets)]
                lk += 1
                y_sign = last_y_sign
                ha = "right"
            ax_obj.annotate(
                f"{r['label']} {int(r['election_year'])}",
                (r["election_year"], float(r[y_col]) * y_scale),
                textcoords="offset points",
                xytext=(dx, dy0 * y_sign),
                fontsize=7,
                color=color,
                ha=ha,
                va="bottom" if y_sign > 0 else "top",
                arrowprops=dict(arrowstyle="-", color=color, lw=0.5, alpha=0.55),
                clip_on=False,
            )

    slopes = {}
    for name, pdf, color, lab in [
        ("senate_p_die_6yr", sen_plot, "darkred", "Senate 6yr"),
        ("house_p_die_2yr", house_plot, "steelblue", "House 2yr"),
    ]:
        xv = pdf["election_year"].astype(float).values
        yv = (pdf["p_die"] * 100).astype(float).values
        mask = np.isfinite(xv) & np.isfinite(yv)
        if mask.sum() >= 3:
            b, a = ols_slope(xv[mask], yv[mask])
            xs = np.array([xv[mask].min(), xv[mask].max()])
            ax.plot(
                xs, a + b * xs, color=color, linewidth=1.2, linestyle="--", alpha=0.55,
                label=f"{lab} trend ({b:.3g} pp/yr)",
            )
            slopes[name] = {
                "slope_pp_per_year": b, "intercept": a, "n_years": int(mask.sum()),
            }

    annotate_ends(ax, house_plot, "steelblue", "p_die", y_scale=100,
                  first_y_sign=1, last_y_sign=-1)
    annotate_ends(ax, sen_plot, "darkred", "p_die", y_scale=100,
                  first_y_sign=1, last_y_sign=1)

    ymin, ymax = ax.get_ylim()
    ax.set_ylim(ymin - 1.0, ymax + 3.0)

    ax.set_xlabel("Election / start year")
    ax.set_ylabel("Mean P(die) under Sweden cohort mortality (%)")
    ax.set_title(
        "Congressional leadership — chamber-matched term mortality risk\n"
        "Senate Maj/Min Leaders: 6-year; House Speaker + Maj/Min Leaders: 2-year"
    )
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    p_fig = FIG / "leadership_p_die_2yr_6yr_sweden.png"
    fig.savefig(p_fig, dpi=160, bbox_inches="tight")
    plt.close(fig)

    # --- absolute age figure: Senate vs House ---
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.plot(
        sen_plot["election_year"], sen_plot["mean_age"],
        color="darkred", linewidth=1.4, marker="o", markersize=4.5,
        label="Senate leadership (Maj/Min Leaders)", zorder=2,
    )
    ax.plot(
        house_plot["election_year"], house_plot["mean_age"],
        color="steelblue", linewidth=1.4, marker="o", markersize=4.5,
        label="House leadership (Speaker + Maj/Min Leaders)", zorder=2,
    )

    age_slopes = {}
    for name, pdf, color, lab in [
        ("senate_mean_age", sen_plot, "darkred", "Senate"),
        ("house_mean_age", house_plot, "steelblue", "House"),
    ]:
        xv = pdf["election_year"].astype(float).values
        yv = pdf["mean_age"].astype(float).values
        mask = np.isfinite(xv) & np.isfinite(yv)
        if mask.sum() >= 3:
            b, a = ols_slope(xv[mask], yv[mask])
            xs = np.array([xv[mask].min(), xv[mask].max()])
            ax.plot(
                xs, a + b * xs, color=color, linewidth=1.2, linestyle="--", alpha=0.55,
                label=f"{lab} trend ({b:.3g} yr/yr)",
            )
            age_slopes[name] = {
                "slope_years_per_year": b, "intercept": a, "n_years": int(mask.sum()),
            }

    annotate_ends(ax, house_plot, "steelblue", "mean_age",
                  first_y_sign=-1, last_y_sign=-1)
    annotate_ends(ax, sen_plot, "darkred", "mean_age",
                  first_y_sign=1, last_y_sign=1)

    ymin, ymax = ax.get_ylim()
    ax.set_ylim(ymin - 2.0, ymax + 3.0)
    ax.set_xlabel("Election / start year")
    ax.set_ylabel("Mean absolute age at assumption of office")
    ax.set_title(
        "Congressional leadership — absolute age at start\n"
        "Senate Maj/Min Leaders vs House Speaker + Maj/Min Leaders"
    )
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    p_age = FIG / "leadership_absolute_age.png"
    fig.savefig(p_age, dpi=160, bbox_inches="tight")
    plt.close(fig)

    summary = {
        "n_terms": len(sample),
        "n_senate": len(senate),
        "n_house": len(house),
        "by_office": sample.groupby("office").size().to_dict(),
        "senate_years": len(sen_plot),
        "house_years": len(house_plot),
        "mean_senate_p_die_6yr": float(senate["p_die_6yr_sweden"].mean()),
        "mean_house_p_die_2yr": float(house["p_die_2yr_sweden"].mean()),
        "mean_senate_age": float(senate["age_at_election"].mean()),
        "mean_house_age": float(house["age_at_election"].mean()),
        "slopes": slopes,
        "age_slopes": age_slopes,
        "figures": [str(p_fig), str(p_age)],
        "table": str(OUT_CSV),
        "pooled_table": str(POOLED_CSV),
        "note": "Senate series = 6yr; House series = 2yr (chamber term lengths)",
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(f"Wrote {p_fig}")
    log(f"Wrote {p_age}")
    log(
        f"  mean Senate P(6yr)={summary['mean_senate_p_die_6yr']:.3%}; "
        f"mean House P(2yr)={summary['mean_house_p_die_2yr']:.3%}"
    )
    log(
        f"  mean Senate age={summary['mean_senate_age']:.1f}; "
        f"mean House age={summary['mean_house_age']:.1f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

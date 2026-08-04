"""Life-table helpers for gerontocracy SSA joins."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

LT_COLS = ["qx", "lx", "dx", "Lx", "Tx", "ex"]
RAW_COLS = ["year_or_cohort", "age"] + LT_COLS + ["Dx", "Mx", "Ax", "Nx", "ax", "a12x"]


def parse_ssa_life_table_text(path: Path, year_col: str) -> pd.DataFrame:
    """Parse whitespace-delimited SSA OACT life-table text into a tidy frame."""
    rows = []
    for line in path.read_text(errors="replace").splitlines():
        parts = line.split()
        if len(parts) >= 8 and parts[0].isdigit() and parts[1].isdigit():
            vals = parts[:14] + [None] * max(0, 14 - len(parts))
            rows.append(vals[:14])
    if not rows:
        raise ValueError(f"no life-table rows parsed from {path}")
    df = pd.DataFrame(rows, columns=RAW_COLS)
    for c in RAW_COLS:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["year_or_cohort", "age", "qx", "lx"])
    df[year_col] = df["year_or_cohort"].astype(int)
    df["age"] = df["age"].astype(int)
    out = df[[year_col, "age"] + LT_COLS].copy()
    return out.sort_values([year_col, "age"]).reset_index(drop=True)


def keep_complete_ages(df: pd.DataFrame, group_col: str, min_ages: int = 120) -> pd.DataFrame:
    """Drop truncated trailing groups that lack a full age 0..119 schedule."""
    counts = df.groupby(group_col)["age"].nunique()
    keep = counts[counts >= min_ages].index
    return df[df[group_col].isin(keep)].copy()


def period_from_cohort_lexis(cohort_df: pd.DataFrame) -> pd.DataFrame:
    """Rebuild period (year, age) rows from cohort tables along the Lexis diagonal.

    For historical SSA construction, q_x(year=t, age=x) equals
    q_x(cohort=t-x, age=x).
    """
    out = cohort_df.copy()
    out["year"] = out["cohort"].astype(int) + out["age"].astype(int)
    return out[["year", "age"] + LT_COLS].sort_values(["year", "age"]).reset_index(drop=True)


def lookup_cohort_metrics(cohort_df: pd.DataFrame, cohort: int, age: int) -> dict:
    row = cohort_df[(cohort_df["cohort"] == cohort) & (cohort_df["age"] == age)]
    if row.empty:
        return {"ex_remaining": None, "cohort_survival": None, "cohort_qx": None}
    r = row.iloc[0]
    l0 = cohort_df[(cohort_df["cohort"] == cohort) & (cohort_df["age"] == 0)]["lx"]
    if l0.empty or float(l0.iloc[0]) <= 0:
        surv = None
    else:
        surv = float(r["lx"]) / float(l0.iloc[0])
    return {
        "ex_remaining": float(r["ex"]),
        "cohort_survival": surv,
        "cohort_qx": float(r["qx"]),
    }


def lookup_period_qx(period_df: pd.DataFrame, year: int, age: int) -> float | None:
    row = period_df[(period_df["year"] == year) & (period_df["age"] == age)]
    if row.empty:
        return None
    return float(row.iloc[0]["qx"])

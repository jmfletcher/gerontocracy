"""Load Sweden HMD cohort life tables (mltcoh + cMx fallback)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

# User-specified HMD extract
HMD_ROOT = Path(
    "/Users/jasonfletcher/Dropbox/AI Agents/Cursor Projects/data/hmd_statistics_20251211"
)
MLTCOH_MALE = HMD_ROOT / "c_lt_male/mltcoh_1x1/mltcoh_1x1.txt"
MLTCOH_FEMALE = HMD_ROOT / "c_lt_female/fltcoh_1x1/fltcoh_1x1.txt"
CMX_1X1 = HMD_ROOT / "c_death_rates/cMx_1x1/cMx_1x1.txt"
PERIOD_MALE = HMD_ROOT / "lt_male/mltper_1x1/mltper_1x1.txt"
PERIOD_FEMALE = HMD_ROOT / "lt_female/fltper_1x1/fltper_1x1.txt"

SEX_FILES = {
    "male": MLTCOH_MALE,
    "female": MLTCOH_FEMALE,
}
PERIOD_FILES = {
    "male": PERIOD_MALE,
    "female": PERIOD_FEMALE,
}

# qx_source tags
SRC_OBSERVED = "observed_cohort"
SRC_PERIOD = "period_lexis"          # calendar year within HMD period range
SRC_FORECAST = "forecast_held_forward"  # beyond last period year: hold latest period q(x)


def _float_or_nan(value: str) -> float:
    if value in (".", "NA", ""):
        return np.nan
    try:
        return float(value)
    except ValueError:
        return np.nan


def mx_to_qx(mx: float) -> float:
    if not np.isfinite(mx) or mx < 0:
        return np.nan
    return 1.0 - np.exp(-mx)


def life_table_from_qx(qx_df: pd.DataFrame, *, radix: float = 100_000.0) -> pd.DataFrame:
    """Build lx, Lx, ex from cohort q(x) using HMD-style ax values."""
    sub = qx_df.sort_values("age").dropna(subset=["qx"]).reset_index(drop=True)
    ages = sub["age"].astype(int).values
    qx = sub["qx"].astype(float).values
    n = len(ages)
    ax = np.full(n, 0.5)
    for i, age in enumerate(ages):
        if age == 0:
            ax[i] = 0.30
        elif age <= 4:
            ax[i] = 0.45
    lx = np.zeros(n)
    dx = np.zeros(n)
    Lx = np.zeros(n)
    lx[0] = radix
    for i in range(n):
        q = min(max(qx[i], 0.0), 1.0)
        dx[i] = lx[i] * q
        Lx[i] = lx[i] - ax[i] * dx[i]
        if i < n - 1:
            lx[i + 1] = max(lx[i] - dx[i], 0.0)
    Tx = np.cumsum(Lx[::-1])[::-1]
    ex = np.divide(Tx, lx, out=np.zeros_like(Tx), where=lx > 0)
    return pd.DataFrame({"age": ages, "qx": qx, "lx": lx, "dx": dx, "Lx": Lx, "Tx": Tx, "ex": ex})


def parse_mltcoh_sweden(sex: str = "male") -> pd.DataFrame:
    path = SEX_FILES[sex]
    if not path.exists():
        raise FileNotFoundError(path)
    rows = []
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) < 11 or parts[0] != "SWE":
            continue
        try:
            cohort = int(parts[1])
            age = 110 if parts[2] == "110+" else int(parts[2])
        except ValueError:
            continue
        rows.append({
            "cohort": cohort,
            "age": age,
            "qx": _float_or_nan(parts[4]),
            "lx": _float_or_nan(parts[6]),
            "dx": _float_or_nan(parts[7]),
            "Lx": _float_or_nan(parts[8]),
            "Tx": _float_or_nan(parts[9]),
            "ex": _float_or_nan(parts[10]),
            "source": "hmd_mltcoh_1x1",
        })
    return pd.DataFrame(rows)


def parse_cmx_sweden(sex: str = "male") -> pd.DataFrame:
    """Return (cohort, age, qx) from HMD cMx (Male/Female column)."""
    if not CMX_1X1.exists():
        raise FileNotFoundError(CMX_1X1)
    # columns: PopName Year Age Female Male Total
    col_i = 4 if sex == "male" else 3
    rows = []
    for line in CMX_1X1.read_text().splitlines():
        parts = line.split()
        if len(parts) < 6 or parts[0] != "SWE":
            continue
        try:
            cohort = int(parts[1])
            age = 110 if parts[2] == "110+" else int(parts[2])
        except ValueError:
            continue
        mx = _float_or_nan(parts[col_i])
        qx = mx_to_qx(mx)
        if not np.isfinite(qx):
            continue
        rows.append({"cohort": cohort, "age": age, "qx": qx})
    return pd.DataFrame(rows)


def parse_period_sweden(sex: str = "male") -> pd.DataFrame:
    """Sweden period life-table q(x) by calendar year and age."""
    path = PERIOD_FILES[sex]
    if not path.exists():
        raise FileNotFoundError(path)
    rows = []
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) < 11 or parts[0] != "SWE":
            continue
        try:
            year = int(parts[1])
            age = 110 if parts[2] == "110+" else int(parts[2])
        except ValueError:
            continue
        qx = _float_or_nan(parts[4])
        if not np.isfinite(qx):
            continue
        rows.append({"year": year, "age": age, "qx": qx})
    return pd.DataFrame(rows)


def _observed_cohort_qx(sex: str, cohorts: set[int] | None) -> pd.DataFrame:
    """Observed Sweden cohort qx: mltcoh preferred, else finite cMx cells."""
    mlt = parse_mltcoh_sweden(sex)
    if cohorts is not None:
        mlt = mlt[mlt["cohort"].isin(cohorts)]
    mlt = mlt.dropna(subset=["qx"])[["cohort", "age", "qx"]].copy()
    mlt["qx_source"] = SRC_OBSERVED

    cmx = parse_cmx_sweden(sex)
    if cohorts is not None:
        cmx = cmx[cmx["cohort"].isin(cohorts)]
    cmx = cmx.dropna(subset=["qx"])[["cohort", "age", "qx"]].copy()
    cmx["qx_source"] = SRC_OBSERVED

    # Prefer mltcoh where both exist
    if len(mlt) and len(cmx):
        cmx = cmx.merge(
            mlt[["cohort", "age"]], on=["cohort", "age"], how="left", indicator=True
        )
        cmx = cmx[cmx["_merge"] == "left_only"].drop(columns="_merge")
    parts = [p for p in (mlt, cmx) if len(p)]
    if not parts:
        return pd.DataFrame(columns=["cohort", "age", "qx", "qx_source"])
    return pd.concat(parts, ignore_index=True)


def extend_cohorts_with_forecasts(
    sex: str = "male",
    *,
    cohorts: set[int] | None = None,
    age_max: int = 110,
) -> pd.DataFrame:
    """Complete Sweden cohort qx to `age_max` using period Lexis + held-forward forecast.

    For missing (cohort, age):
      - calendar year y=cohort+age ≤ last period year → period q(x) (period_lexis)
      - y > last period year → q(x) from last period year (forecast_held_forward)
    Then rebuild lx/ex from the completed qx schedule.
    """
    observed = _observed_cohort_qx(sex, cohorts)
    period = parse_period_sweden(sex)
    if period.empty:
        raise ValueError("Sweden period life table empty")
    period_max = int(period["year"].max())
    period_lookup = {
        (int(r.year), int(r.age)): float(r.qx) for r in period.itertuples(index=False)
    }
    latest_age_qx = {
        int(a): float(q)
        for a, q in period.loc[period["year"] == period_max, ["age", "qx"]].itertuples(index=False)
    }

    if cohorts is None:
        cohorts = set(int(c) for c in observed["cohort"].unique())
    cohorts = sorted(int(c) for c in cohorts)

    obs_map: dict[tuple[int, int], float] = {
        (int(r.cohort), int(r.age)): float(r.qx)
        for r in observed.itertuples(index=False)
    }

    rows = []
    for cohort in cohorts:
        qx_rows = []
        for age in range(0, age_max + 1):
            key = (cohort, age)
            if key in obs_map:
                qx_rows.append({
                    "cohort": cohort, "age": age, "qx": obs_map[key],
                    "qx_source": SRC_OBSERVED,
                })
                continue
            cal = cohort + age
            if cal <= period_max and (cal, age) in period_lookup:
                qx_rows.append({
                    "cohort": cohort, "age": age, "qx": period_lookup[(cal, age)],
                    "qx_source": SRC_PERIOD,
                })
            elif age in latest_age_qx:
                qx_rows.append({
                    "cohort": cohort, "age": age, "qx": latest_age_qx[age],
                    "qx_source": SRC_FORECAST,
                })
            # else leave gap
        if len(qx_rows) < 10:
            continue
        qx_df = pd.DataFrame(qx_rows)
        lt = life_table_from_qx(qx_df[["age", "qx"]])
        lt = lt.merge(qx_df[["age", "qx_source"]], on="age", how="left")
        lt["cohort"] = cohort
        n_obs = int((lt["qx_source"] == SRC_OBSERVED).sum())
        n_per = int((lt["qx_source"] == SRC_PERIOD).sum())
        n_fc = int((lt["qx_source"] == SRC_FORECAST).sum())
        if n_fc > 0:
            lt["source"] = "hmd_cohort_plus_forecast"
        elif n_per > 0:
            lt["source"] = "hmd_cohort_plus_period_lexis"
        else:
            lt["source"] = "hmd_observed_cohort"
        lt["n_ages_observed"] = n_obs
        lt["n_ages_period"] = n_per
        lt["n_ages_forecast"] = n_fc
        lt["period_max_year"] = period_max
        rows.append(lt)

    if not rows:
        return pd.DataFrame()
    out = pd.concat(rows, ignore_index=True)
    return out.sort_values(["cohort", "age"]).reset_index(drop=True)


def build_sweden_cohort_table(
    sex: str = "male",
    *,
    cohorts: set[int] | None = None,
) -> pd.DataFrame:
    """Prefer published mltcoh; fill missing cohorts from cMx life tables."""
    mlt = parse_mltcoh_sweden(sex)
    if cohorts is not None:
        mlt = mlt[mlt["cohort"].isin(cohorts)]
    have = set(mlt["cohort"].unique()) if len(mlt) else set()

    cmx = parse_cmx_sweden(sex)
    if cohorts is not None:
        cmx = cmx[cmx["cohort"].isin(cohorts)]
    need = sorted(set(cmx["cohort"].unique()) - have)
    if cohorts is not None:
        need = [c for c in need if c in cohorts]

    built = []
    for c in need:
        sub = cmx[cmx["cohort"] == c][["age", "qx"]].copy()
        if sub.empty or sub["qx"].notna().sum() < 10:
            continue
        lt = life_table_from_qx(sub)
        lt["cohort"] = c
        lt["source"] = "hmd_cMx_1x1_life_table"
        built.append(lt)

    frames = []
    if len(mlt):
        frames.append(mlt[["cohort", "age", "qx", "lx", "dx", "Lx", "Tx", "ex", "source"]])
    if built:
        frames.append(pd.concat(built, ignore_index=True)[
            ["cohort", "age", "qx", "lx", "dx", "Lx", "Tx", "ex", "source"]
        ])
    if not frames:
        return pd.DataFrame(
            columns=["cohort", "age", "qx", "lx", "dx", "Lx", "Tx", "ex", "source"]
        )
    out = pd.concat(frames, ignore_index=True)
    out = out.sort_values(["cohort", "age"]).drop_duplicates(["cohort", "age"], keep="first")
    return out.reset_index(drop=True)


def lookup_sweden_metrics(df: pd.DataFrame, cohort: int, age: int) -> dict:
    row = df[(df["cohort"] == cohort) & (df["age"] == age)]
    if row.empty:
        return {
            "ex_remaining": None,
            "cohort_survival": None,
            "cohort_qx": None,
            "sweden_source": None,
        }
    r = row.iloc[0]
    l0 = df[(df["cohort"] == cohort) & (df["age"] == 0)]["lx"]
    surv = None
    if not l0.empty and float(l0.iloc[0]) > 0 and pd.notna(r["lx"]):
        surv = float(r["lx"]) / float(l0.iloc[0])
    return {
        "ex_remaining": float(r["ex"]) if pd.notna(r["ex"]) else None,
        "cohort_survival": surv,
        "cohort_qx": float(r["qx"]) if pd.notna(r["qx"]) else None,
        "sweden_source": str(r["source"]) if "source" in r and pd.notna(r["source"]) else None,
    }


def _lx_at(df: pd.DataFrame, cohort: int, age: int) -> float | None:
    row = df[(df["cohort"] == cohort) & (df["age"] == age)]
    if row.empty or pd.isna(row.iloc[0]["lx"]):
        return None
    val = float(row.iloc[0]["lx"])
    return val if val > 0 else None


def _qx_at(df: pd.DataFrame, cohort: int, age: int) -> float | None:
    row = df[(df["cohort"] == cohort) & (df["age"] == age)]
    if row.empty or pd.isna(row.iloc[0]["qx"]):
        return None
    return float(row.iloc[0]["qx"])


def p_die_within_years(
    df: pd.DataFrame,
    cohort: int,
    age: int,
    years: float,
) -> dict:
    """Probability of dying within `years` under Sweden cohort mortality.

    Uses l(x+n)/l(x) when both lx are available; otherwise the product of
    annual (1-q) over completed years, with a fractional last year via 1-(1-q)^f.
    """
    if years is None or years <= 0 or pd.isna(years):
        return {"p_die": None, "p_survive": None, "method": None, "years": years}

    n_whole = int(np.floor(years))
    frac = float(years - n_whole)
    age_end = age + n_whole

    lx0 = _lx_at(df, cohort, age)
    lx1 = _lx_at(df, cohort, age_end)
    method = None
    p_survive = None

    if lx0 is not None and lx1 is not None:
        p_survive = lx1 / lx0
        method = "lx_ratio"
        if frac > 1e-9:
            q = _qx_at(df, cohort, age_end)
            if q is None or not np.isfinite(q):
                return {"p_die": None, "p_survive": None, "method": "missing_qx_fraction", "years": years}
            # survive additional fraction of year
            p_survive *= (1.0 - q) ** frac
            method = "lx_ratio_plus_fraction"
    else:
        # product of one-year survivals
        p_survive = 1.0
        method = "qx_product"
        for a in range(age, age + n_whole):
            q = _qx_at(df, cohort, a)
            if q is None or not np.isfinite(q):
                return {"p_die": None, "p_survive": None, "method": "missing_qx", "years": years}
            p_survive *= max(0.0, 1.0 - min(q, 1.0))
        if frac > 1e-9:
            q = _qx_at(df, cohort, age + n_whole)
            if q is None or not np.isfinite(q):
                return {"p_die": None, "p_survive": None, "method": "missing_qx_fraction", "years": years}
            p_survive *= (1.0 - min(q, 1.0)) ** frac

    p_survive = float(min(max(p_survive, 0.0), 1.0))
    return {
        "p_die": 1.0 - p_survive,
        "p_survive": p_survive,
        "method": method,
        "years": float(years),
    }


def _source_at(df: pd.DataFrame, cohort: int, age: int) -> str | None:
    row = df[(df["cohort"] == cohort) & (df["age"] == age)]
    if row.empty:
        return None
    if "qx_source" not in row.columns:
        return SRC_OBSERVED
    val = row.iloc[0]["qx_source"]
    return None if pd.isna(val) else str(val)


def p_die_within_years_tracked(
    df: pd.DataFrame,
    cohort: int,
    age: int,
    years: float,
) -> dict:
    """Like p_die_within_years, plus share of one-year steps not from observed cohort qx."""
    base = p_die_within_years(df, cohort, age, years)
    if base["p_die"] is None or years is None or years <= 0 or pd.isna(years):
        return {
            **base,
            "forecast_share": None,
            "n_steps": None,
            "n_imputed_steps": None,
            "step_sources": None,
        }
    n_whole = int(np.floor(float(years)))
    # Count completed one-year intervals used in the product / lx path
    ages = list(range(age, age + max(n_whole, 1)))
    if n_whole == 0:
        ages = [age]
    sources = []
    for a in ages[:n_whole] if n_whole > 0 else ages:
        sources.append(_source_at(df, cohort, a) or SRC_FORECAST)
    # If fractional year, include that age's source too
    frac = float(years) - n_whole
    if frac > 1e-9:
        sources.append(_source_at(df, cohort, age + n_whole) or SRC_FORECAST)
    n_imp = sum(1 for s in sources if s != SRC_OBSERVED)
    return {
        **base,
        "forecast_share": n_imp / len(sources) if sources else None,
        "n_steps": len(sources),
        "n_imputed_steps": n_imp,
        "step_sources": sources,
    }

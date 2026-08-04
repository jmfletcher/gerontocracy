# Gerontocracy: Relative Age of US Leadership since 1900

Compare **absolute** age at election of core US elected officials to **relative** age
measured against SSA mortality:

- **A.** Remaining cohort life expectancy \(e_x\) at election age
- **B.** Cohort survival to election age (\(l_x / l_0\))
- **D.** Period age-specific mortality \(q_x\) in the election year

**Question:** Has relative age risen over time, or only absolute age?

## v1 offices

President, Vice President, House Speaker, Senate Majority Leader, Senate Minority Leader,
House Majority Leader, House Minority Leader.

(Later: all senators.)

## Layout

```
projects/gerontocracy/
  README.md
  ANALYSIS_PLAN.md
  DECISION_LOG.md
  code/python/
  data/raw/{ssa,wikipedia}/
  data/intermediate/
  outputs/{tables,figures}/
```

## Pipeline

```bash
cd "projects/gerontocracy/code/python"
python3 00_download_ssa.py
python3 01_tidy_ssa_cohort.py
python3 02_tidy_ssa_period.py
python3 03_scrape_wikipedia_leaders.py
python3 04_build_leader_panel.py
python3 05_merge_mortality_metrics.py
python3 06_plot_absolute_vs_relative.py
# President-only analysis vs Sweden HMD cohort mortality
python3 07_tidy_hmd_sweden_cohort.py
python3 08_presidents_sweden_metrics.py
python3 09_plot_presidents_sweden.py
python3 10_presidents_die_in_office.py
# All senators, pooled by election year (Sweden HMD cohort reference)
python3 11_build_senators_panel.py
python3 12_senators_sweden_metrics.py
python3 13_plot_senators_pooled.py
# Senate & House leadership: 2yr vs 6yr P(die) (Sweden)
python3 14_leadership_p_die_2yr_6yr.py
```

Requires: `pandas`, `pyarrow`, `matplotlib`, `requests`, `numpy` (use project `.venv`).

## Data sources

| Layer | Source |
|-------|--------|
| Cohort / period life tables | SSA OACT TR2024 Alt2 (intermediate) where projected; historical qx assumption-invariant |
| Leadership roster | Wikipedia lists + Wikidata birth dates (`P569`) via page title → QID |

**SSA note:** Direct SSA downloads are often truncated at 1MB. Tidied cohort tables keep
complete ages 0–119 for birth cohorts ~1900–2000. Period gaps (e.g. 2002–2021) are
filled from the cohort Lexis diagonal (`period_source=cohort_lexis`).

**v1 analysis sample:** `birth_year >= 1900` and successful SSA join (n≈105 office
starts). Pre-1900 births are retained with `metric_na_reason` for a later HMD extension
(see ANALYSIS_PLAN).

See [ANALYSIS_PLAN.md](ANALYSIS_PLAN.md) for metrics, sample rules, and the pre-1900 extension path.

## Outputs

- Figures: `outputs/figures/absolute_age_by_office.png`, `absolute_vs_relative_panels.png`, `decade_means_panels.png`
- Tables: `outputs/tables/leaders_with_mortality.csv`, `trend_slopes.csv`, `decade_means.csv`

### Presidents vs Sweden HMD cohort

Reference mortality: Sweden HMD cohort life tables
(`…/data/hmd_statistics_20251211` — `mltcoh_1x1` through birth cohort 1933;
later cohorts from `cMx_1x1` via \(q=1-e^{-m}\)).

- Table: `outputs/tables/presidents_sweden_mortality.csv`, `presidents_sweden_trend_slopes.csv`
- Figures: `presidents_sweden_absolute_vs_relative.png`, `presidents_absolute_age.png`,
  `presidents_sweden_relative_metrics.png`, `presidents_p_die_4yr_sweden.png`,
  `presidents_p_die_1yr_vs_4yr_sweden.png`
- Die-in-office table: `outputs/tables/presidents_die_in_office_sweden.csv`
  (`p_die_4yr_sweden` = \(1 - \ell_{x+4}/\ell_x\) under Sweden cohort LT)

### Senators (all, pooled by election year)

Source: [`unitedstates/congress-legislators`](https://github.com/unitedstates/congress-legislators)
YAML (historical + current). One row per Senate term start; election year inferred
from term start (Jan–Mar → prior year).

- Panel: `data/intermediate/senators_sweden_mortality.parquet` (~3,868 terms with Sweden metrics)
- Pooled table: `outputs/tables/senators_pooled_by_election_year.csv`
- Figures: `senators_pooled_absolute_vs_relative.png`, `senators_pooled_p_die_6yr_sweden.png`,
  `senators_decade_age_vs_ex.png`, `senators_n_by_election_year.png`
- Open cohorts: missing ages filled with Sweden **period Lexis** \(q_x\), then
  **held-forward** latest period age schedule for future years. Dot color on the
  6-year die figure = mean share of term-years not from observed cohort rates.

### Congressional leadership (Speaker + floor leaders)

Offices: House Speaker; Senate/House Majority & Minority Leaders. Senate floor leaders
from the [official Senate Historical Office list](https://www.senate.gov/senators/majority-minority-leaders.htm)
(back to Arthur P. Gorman, 1889); House Speaker/floor leaders from Wikipedia + Wikidata.
Sweden cohort + same forecast fill as senators. One figure, two series matched to chamber
term length: **Senate leadership** = P(die within **6 years**);
**House leadership** = P(die within **2 years**); each pooled by election/start year.

- Table: `outputs/tables/leadership_sweden_mortality.csv`,
  `leadership_pooled_p_die_by_election_year.csv`
- Figures: `leadership_p_die_2yr_6yr_sweden.png`, `leadership_absolute_age.png`

## AI acknowledgment

If sharing or publishing a manuscript from this project, include on page 1:

> During the preparation of this work the author used Cursor in order to assist in code
> editing, text edits, and reference management. After using this tool/service, the author
> reviewed and edited the content as needed and take(s) full responsibility for its content.

Cite: Sant'Anna, Pedro H. C. *My Claude Code Setup*. https://psantanna.com/claude-code-my-workflow/

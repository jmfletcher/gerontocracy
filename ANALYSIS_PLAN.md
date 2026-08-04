# Analysis Plan — Gerontocracy

## Question

Has the **relative** age of core US leadership risen since 1900, or only **absolute** age?

## Sample (v1)

**Offices:** President, Vice President, Speaker of the House, Senate Majority Leader,
Senate Minority Leader, House Majority Leader, House Minority Leader.

**Unit:** One row per person–office–ascension (each new term/start in that office).

**Age:** Completed years at `election_or_start_date` (Wikidata/Wikipedia term start).

**SSA join window (analysis sample):**
- `election_year >= 1900`
- `birth_year >= 1900` for cohort metrics A/B
- Period metric D requires a period table year covering `election_year`

Rows outside the join window are retained with NA metrics and a `metric_na_reason` code
(scaffold for pre-1900 extension).

## Metrics

| Code | Metric | Definition |
|------|--------|------------|
| Absolute | `age_at_election` | Completed years at start |
| A | `ex_remaining` | Cohort \(e_x\) for birth cohort \(b\), age \(x\) |
| B | `cohort_survival` | \(l_x(b) / l_0(b)\) |
| D | `period_qx` | Period \(q_x(t)\) in election/start year \(t\) |

Derived: `expected_age_at_death = age + ex_remaining`.

Sex-matched SSA tables (male/female). Flag `sex_table` used.

## Primary figures / tests

1. Time series of absolute age by office (+ pooled).
2. Parallel panels: remaining \(e_x\), cohort survival, period \(q_x\).
3. Trend slopes: OLS of each metric on `election_year` (by office and pooled).

**Interpretation:** Absolute age ↑ with flat/↑ remaining \(e_x\) and flat/↓ period \(q_x\)
→ longevity gains; remaining \(e_x\) ↓ and more extreme survival / higher contemporaneous
\(q_x\) at leadership ages → relative gerontocracy.

## Pre-1900 extension (not implemented in v1 joins)

v1 SSA joins require `birth_year >= 1900`, so the analysis sample is concentrated in
post-WWII leadership (many 1900–1945 officeholders were born before 1900 and are
flagged `birth_before_1900` / `election_before_1900` in `leaders_panel`).

**Path to extend coverage:**

1. **Period mortality before SSA / fill gaps:** Use HMD USA period life tables
   (`mltper_1x1`) and/or historical US decennial life tables for calendar-year
   \(q_x\). Sibling path used elsewhere in the factory:
   `../Cohort Mortality Lleras Muney/Data/hmd_statistics_20251211/`.
2. **Cohort mortality for birth years < 1900:** Build synthetic cohorts by walking
   period \(q_x\) along Lexis diagonals (calendar year = cohort + age), matching the
   approach in `replications/price_vs_hmd` HMD crosscheck. Flag rows as
   `partial_cohort` when the diagonal mixes observed and projected/gappy years.
3. **Leadership roster:** Wikipedia scrape already returns pre-1900 presidents, VPs,
   and speakers; no scrape change required — only the mortality join in
   `05_merge_mortality_metrics.py`.
4. **v1 scaffold:** `metric_na_reason` codes (`birth_before_1900`,
   `election_before_1900`, `missing_dates_or_age`) mark rows for the extension;
   do not invent synthetic joins in v1.

**Suggested implementation order for v2:**
1. Tidy HMD US period males/females → `ssa`-compatible `(year, age, qx, lx, ex)`.
2. Construct synthetic cohorts for birth years 1800–1899 from that period surface.
3. Re-run merge with a `mortality_source` column (`ssa` vs `hmd_synthetic`).
4. Sensitivity: restrict to ages/years where HMD coverage is complete.

## Presidents vs Sweden HMD (added)

Separate arm: US presidents only, with **Sweden** HMD cohort mortality as the reference
(not US SSA). Scripts `07`–`09`. Metrics: absolute age, Sweden \(e_x\), Sweden
\(l_x/l_0\), Sweden cohort \(q_x\) at inauguration age. Source path:
`/Users/jasonfletcher/Dropbox/AI Agents/Cursor Projects/data/hmd_statistics_20251211`.
Published `mltcoh_1x1` through birth cohort 1933; later cohorts from `cMx_1x1`
life tables. Open/recent cohorts may lack high ages (e.g. Trump 2025 at age 78).

## Later expansion

All senators: reuse scrape patterns; add Senate class/election lists; SSA layer unchanged.

## AI acknowledgment

Include on page 1 of any shared manuscript (see README). Cite Sant'Anna Claude Code workflow.

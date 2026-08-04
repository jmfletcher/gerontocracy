# Decision Log — Gerontocracy

| Date | Decision | Rationale |
|------|----------|-----------|
| 2026-08-01 | v1 offices = President, VP, House Speaker, Senate Maj/Min Leader, House Maj/Min Leader | Core national leadership; broaden to all senators later |
| 2026-08-01 | Primary metrics A, B, D (not age/e0) | Remaining LE, cohort survival, period qx answer absolute vs relative age |
| 2026-08-01 | SSA Alt II (intermediate) for projected portions; historical qx assumption-invariant | Standard Trustees best-estimate; matches factory notes on Alt invariance for historical qx |
| 2026-08-01 | Sex-matched life tables | Female leaders use female tables; males use male |
| 2026-08-01 | Age = completed years at office start date | Exact birth + start dates when available |
| 2026-08-01 | Analysis join requires birth_year >= 1900 for cohort metrics | SSA cohort tables begin 1900 |
| 2026-08-01 | Python-only (no Stata parity) | Descriptive scrape + merge project |
| 2026-08-01 | Prefer Wikidata + Wikipedia list tables over HTML-only | More stable birth/term dates; cache raw JSON |
| 2026-08-01 | Party leaders from Dem/Rep leader columns; majority via Majority marker (Senate) or Speaker party (House) | Wikipedia tables do not label majority/minority leader directly |
| 2026-08-01 | Collapse consecutive same person–office rows | Wikipedia repeats leaders each Congress; count new ascensions |
| 2026-08-01 | Lexis-fill period gaps from cohort tables when hist/alt2 files truncated | SSA fetch tooling caps ~1MB; preserves period qx for modern elections |
| 2026-08-01 | Analysis sample requires birth_year>=1900 | SSA cohort tables begin 1900; pre-1900 → HMD synthetic path later |
| 2026-08-02 | President-only arm uses Sweden HMD cohort as reference (not US SSA) | External longevity benchmark; mltcoh to 1933, cMx life tables after |
| 2026-08-02 | HMD root = `Cursor Projects/data/hmd_statistics_20251211` | User-specified extract path |
| 2026-08-02 | Die-in-office measure = \(1-\ell_{x+4}/\ell_x\) (Sweden cohort), plus spell-length variant | Comparable 4-year term risk; counterfactual Swedish mortality |
| 2026-08-02 | All senators from congress-legislators YAML (not Wikipedia scrape) | Complete term history + birthdays; Wikidata rate-limited |
| 2026-08-02 | Senator election year = start.year−1 if start in Jan–Mar else start.year | Maps January seating to prior November election |
| 2026-08-02 | Senator pooled figures use year means (n≥3); 6-year die-in-term risk | Matches Senate term length; parallel to president Sweden panels |
| 2026-08-02 | Null Sweden e(x) unless cohort table extends ≥25 ages past seating age | Open cMx cohorts truncate Tx and understate remaining LE |
| 2026-08-02 | Extend open Sweden cohorts: period Lexis fill + held-forward latest period q(x) | Cover all senators’ 6-year risks; color dots by imputed share |
| 2026-08-02 | Expand Wikipedia president terms into 4-year inaugurations; don’t collapse presidents | Captures Clinton/Trump (and other) second terms |
| 2026-08-02 | Leadership figure: Senate series = 6yr P(die); House series = 2yr P(die) | Match chamber term lengths; Sweden + forecast fill |
| 2026-08-02 | Senate Maj/Min Leaders from senate.gov official list (not Wikipedia) | Adds pre-1919 leaders (Gorman, Kern, Gallinger, etc.); Historical Office source |

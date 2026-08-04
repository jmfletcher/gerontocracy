# SSA OACT life tables (raw)

Trustees Report 2024 files from SSA Office of the Chief Actuary.

| File | Content |
|------|---------|
| `ssa_cohort_{male,female}_alt2_TR2024.txt` | Cohort life tables, Alt2 (intermediate) |
| `ssa_period_{male,female}_hist_TR2024.txt` | Historical period tables |
| `ssa_period_{male,female}_alt2_TR2024.txt` | Projected period tables (Alt2) |

URLs follow:
`https://www.ssa.gov/oact/HistEst/{CohLifeTables,PerLifeTables}/2024/...`

SSA often returns HTTP 403 to non-browser clients; large text files may also truncate
at 1,000,000 bytes. Tidy scripts drop incomplete trailing cohorts/years and Lexis-fill
period gaps from cohort tables.

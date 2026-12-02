# Methodology

## Data flow
Adzuna API → raw JSON (`data/raw/`) → `normalize()` → database `job_postings` (Turso, or local SQLite if Turso is not configured) → weekly counts → statistics / anomalies / forecasts → dashboard.
OEWS and O*NET files are imported separately into `oews_wages` and `onet_skills`.

## Storage
Tables are created with identical SQL on Turso and SQLite. `db.py` talks to Turso over its HTTPS interface (`POST /v2/pipeline`,
Bearer token), sending rows in batches of 200 inside transactions. Settings come from `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN`
(`.env` locally, Secrets box on Streamlit Cloud). Safeguards: credentials never appear in messages; an explicit file path always means
local SQLite; synthetic demo rows are refused in the real database unless loaded by `demo-turso`, and demo and real rows are never mixed.

## Reference data (BLS sectors and outlook)
Two small CSV files in `data/reference/` hold real figures read from BLS web pages (Economy at a Glance for the Orlando metro area; Occupational
Outlook Handbook projections for 2025-35). `reference.py` loads and validates them; `panels.py` draws the dashboard tabs. Each row carries its source
address and retrieval date. Tests check internal consistency (sector jobs sum to the total; each occupation's job change matches its growth percentage).
Job openings (JOLTS, `bls_jolts_openings.csv`: four monthly series with BLS series IDs, U.S. industry and Florida all-industry, seasonally adjusted, newest U.S. month preliminary) come from a monthly employer survey; they are national by industry, not Orlando. Sector data measure net jobs held, not openings; projections are U.S.-wide estimates, and openings include replacement of people who leave.

## Collection
One Adzuna search per occupation using the exact title phrase (`what_phrase`) within `ADZUNA_DISTANCE_KM` of the location.
API calls ≤ occupations × terms × pages. Errors never print credentials.

## Collection: Greenhouse
One request per listed employer board (`content=true` for descriptions), 1 second apart. Jobs are kept only if the location text
contains an Orlando-area place name (whole word) and the title matches one of the ten occupations. Date = `first_published` if
supplied, else the date first seen; `updated_at` is never used because it changes on every edit. On later runs the stored date is
kept so unchanged jobs do not drift into the newest week. Coverage is limited to listed employers that use Greenhouse; salary is not collected.

## Cleaning
- Flatten nested fields; trim titles; drop empty titles and unparseable dates.
- De-duplicate on posting id. Reposts with new ids are **not** detected.
- Occupation = whole-phrase title match; if none matches, fall back to the occupation that was searched
  (`mapping_method = search_query`); otherwise `other` (excluded from charts).
- Salaries: non-positive values become missing; never imputed. Adzuna-estimated salaries are flagged and excluded from medians.
- Weeks run Monday–Sunday. An incomplete final week is dropped. Weeks with no postings are real zeros.

## Statistics
Per occupation: mean/median/SD of weekly postings, 4-week vs previous-4-week change, OLS trend slope with p-value.
With autocorrelated, noisy counts the p-value is only a rough guide.

## Anomalies
Primary: robust z-score of each week against the median and MAD of the **preceding 12 weeks** (no look-ahead); the scale is
floored at √median (Poisson noise); |z| ≥ 3.5 is flagged. Secondary: IsolationForest on counts (ignores time order; exploratory).
A flag is a prompt to investigate, not evidence of an event.

## Skills
Case-insensitive regular expressions in `config.SKILLS` over descriptions. Trend = share of postings mentioning the skill in the
latest 90 days vs the 90 days before, flagged `low_sample` below 30 postings per window. Adzuna descriptions are often truncated,
so shares understate true skill requirements.

## Forecasting
Target: weekly postings per occupation, horizon 4 weeks. Features: last 4 weekly values and their mean (no calendar or future
information). Multi-step forecasts are recursive.

| Model | Description |
|---|---|
| `baseline_ma4` | Repeat the mean of the last 4 weeks |
| `ridge` | Ridge regression (α = 1) |
| `random_forest` | 60 trees, min leaf 2 |

**Evaluation:** walk-forward — for each of the latest 8 start points, train only on earlier weeks, forecast 4 weeks, compare to actuals
(MAE, RMSE, improvement vs baseline).

**Status labels**

| Weeks of history | Label |
|---|---|
| < 16 | no forecast |
| 16–51 | `experimental` |
| ≥ 52, a model's MAE ≤ 95% of baseline MAE | `validated_beats_baseline` |
| ≥ 52, otherwise | `baseline_preferred` (baseline used) |

"Validated" means only that it beat the baseline on recent history; it is not a guarantee. Eight test points is a small sample, and
52 weeks cannot capture multi-year cycles or confirm holiday effects (only one year of each). The shaded band is ±1.28 × RMSE of past
walk-forward errors, a rough guide only.

## Known limitations
Snapshot bias in single collections; board coverage and duplicate postings; keyword misclassification; sparse salary data;
approximate SOC crosswalk; OEWS annual and lagged; demo data is synthetic and its "validated" results are meaningless.

# Data sources and imports

Downloaded datasets stay local (`data/raw/` is git-ignored). Record release dates, file names and retrieval dates for your report.

## Adzuna job postings (collected by the app)
Needs `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` in `.env`. Run `python -m laboriq ingest-adzuna`. Raw responses are archived in `data/raw/adzuna_*.json`.
Results are a convenience sample of indexed postings, not a census. Follow Adzuna's terms, quotas and attribution rules.

## Greenhouse job boards (collected by the app, no key)
List employer board tokens in `data/greenhouse_boards.txt` (template: `greenhouse_boards.example.txt`), then run
`python -m laboriq ingest-greenhouse`. Public read-only API: <https://developers.greenhouse.io/job-board.html>. Raw results go to
`data/raw/greenhouse_*.json`. Only Orlando-area, title-matched jobs are stored. Coverage is limited to the employers you list.

## BLS reference tables (already included, shown on the Sectors and Outlook tabs)
`data/reference/bls_orlando_sectors.csv` (Orlando job growth by sector, from the BLS
[Economy at a Glance](https://www.bls.gov/eag/eag.fl_orlando_msa.htm) page) and `data/reference/bls_outlook_2025_35.csv` (U.S. ten-year
projections by occupation, from the BLS [Occupational Outlook Handbook](https://www.bls.gov/ooh/); one page per occupation, linked in each
row). Both were read by hand on 2026-12-01; every row records its `source_url` and `retrieved` date. They are **not** refreshed
automatically: to update them, re-read the BLS page and edit the CSV (and the `retrieved` date). Sector figures count net jobs, not openings,
and the latest month is preliminary; the projections are national estimates, not Orlando forecasts.

## BLS JOLTS job openings (already included, shown on the Openings tab)
`data/reference/bls_jolts_openings.csv` holds monthly job openings (thousands, seasonally adjusted) from the BLS Job Openings and Labor Turnover
Survey: U.S. Information, U.S. Professional and business services, U.S. all industries, and Florida all industries, 2016 onward. Each row records
its BLS series ID and web address (`https://data.bls.gov/timeseries/<series id>`) and the day it was read (2026-12-01). The newest U.S. month
(October 2026) is preliminary; the Florida series I read ended in December 2025. These are national industry figures, not Orlando. To refresh them,
re-read the series pages on data.bls.gov and update the CSV and its `retrieved` date.

## BLS OEWS (you download this)
1. Go to the [BLS OEWS tables page](https://www.bls.gov/oes/tables.htm).
2. Download the **metropolitan and nonmetropolitan area** file (named like `MSA_M2024_dl.xlsx` inside the zip; the exact name changes by year).
3. Run `python -m laboriq import-oews path/to/MSA_M2024_dl.xlsx`.

The importer keeps Orlando-Kissimmee-Sanford rows (area code 36740), detailed occupations only. Suppressed values (`*`, `**`, `#`) become empty.
The reference year is guessed from the file name; override with `--year 2024`. OEWS is an annual cross-sectional estimate, not a time series.
If the file lacks the expected columns the importer says so. BLS column names occasionally change; adjust `benchmarks.py` if needed.

## O*NET (you download this)
1. Download a database release from the [O*NET Resource Center](https://www.onetcenter.org/database.html) and follow its license/attribution terms.
2. Find **Skills.txt** (tab-separated) in the release.
3. Run `python -m laboriq import-onet path/to/Skills.txt`.

Importance (IM) and level (LV) scores are averaged up to 6-digit SOC codes and joined to occupations through the crosswalk in `config.py`.
O*NET describes what occupations require; it is not posting data.

## SOC crosswalk caution
`config.SOC_CROSSWALK` is a **suggested starting point**, not an official mapping. Several groups share a code or have no exact SOC match.
Review it at <https://www.bls.gov/soc/> and note any changes in your report.

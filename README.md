# LABORIQ — AI-Powered Labor Market Intelligence & Forecasting

Explore advertised technology jobs in the **Orlando-Kissimmee-Sanford, FL** area: weekly posting trends,
skill demand, anomaly flags, and **four-week forecasts** (baseline vs Ridge vs Random Forest), with BLS wage and
O*NET skill benchmarks alongside.

> **Honesty first.** The dashboard ships with **synthetic demo data** so it runs with no API keys. Demo numbers are
> random and say nothing about the real market. Forecasts are labeled *experimental* until there are 52+ weeks of
> real history, and a model is only called *validated* if it beats a simple baseline in walk-forward testing.

## What's inside

| Part | File |
|---|---|
| Ten occupations, SOC crosswalk, skill keywords, forecast rules | `src/laboriq/config.py` |
| Database layer: **Turso** (hosted, SQLite-compatible) with a local SQLite fallback | `src/laboriq/db.py` |
| Adzuna collection (one search per occupation, raw JSON archived) | `src/laboriq/ingest.py` |
| Greenhouse collection (public job boards, no key) | `src/laboriq/greenhouse.py` |
| Cleaning, de-duplication, occupation mapping | `src/laboriq/pipeline.py` |
| Skill extraction and skill trends | `src/laboriq/skills.py` |
| BLS OEWS and O*NET importers | `src/laboriq/benchmarks.py` |
| Weekly stats, salary summary, anomaly detection | `src/laboriq/analytics.py` |
| Baseline / Ridge / Random Forest forecasts | `src/laboriq/forecasting.py` |
| Synthetic demo data | `src/laboriq/demo.py` |
| Command-line tools | `src/laboriq/cli.py` |
| Dashboard (purple theme in `.streamlit/config.toml`) | `app.py` |
| Real BLS reference tabs (sectors, ten-year outlook, job openings) | `src/laboriq/panels.py`, `src/laboriq/reference.py`, `data/reference/` |
| Tests | `tests/` |
| Method details and limits | `docs/METHODOLOGY.md` |

> **No API key? No problem.** Steps 1 and 2 below work entirely on synthetic demo data. Real data is optional: use the
> free, key-less **Greenhouse** collector (step 3A) and/or **Adzuna** if you ever get a key (step 3B).

## 1. Run the demo dashboard (no credentials)

```bash
cd /Users/shannon/Documents/LABORIQ
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .      # one-time: lets `python -m laboriq ...` find the project code
streamlit run app.py
```

The dashboard opens in your browser with a red **DEMO DATA — SYNTHETIC** banner. It has ten tabs. The **Benchmarks, Sectors,
Outlook and Openings** tabs show real U.S. Bureau of Labor Statistics data and work even when the database holds no postings; the posting,
skill, anomaly and forecast tabs run on synthetic demo data until you collect real postings.

## 2. Run the tests

```bash
python -m pytest
```

## 2B. Use Turso as the database (hosted SQLite)

By default the project uses a local SQLite file. If you set two values, it uses your **Turso** database instead, with the same
tables, and a deployed Streamlit app can read the same data.

1. Create a free account at [app.turso.tech](https://app.turso.tech) and create a database (any name, any nearby region).
2. On the database page, copy the **URL** (starts with `libsql://`) and click **Create token** to get a token. Turso shows the
   token only once.
3. Put them in your private `.env` file (never in chat, screenshots or Git):
   ```
   TURSO_DATABASE_URL=libsql://your-database.turso.io
   TURSO_AUTH_TOKEN=your-token
   ```
4. Test the connection (prints status only, never your keys):
   ```bash
   python -m laboriq check-turso
   ```
5. Optional, to see the dashboard reading from Turso before you have real data, load the **synthetic** demo rows:
   ```bash
   python -m laboriq demo-turso
   ```
   Pick **My collected data** in the sidebar. The dashboard keeps its red DEMO banner while demo rows are present. Remove them
   with `python -m laboriq clear-demo`. Demo rows and real rows are never mixed in the same database.

**Deploying on Streamlit Cloud:** open your app's Settings → Secrets and paste the same two names with their values (see
`.streamlit/secrets.toml.example`). Turso is reached over plain HTTPS, so nothing extra needs installing.

## 3. Collect real data (when you're ready)

### 3A. Greenhouse (free, no key)
Greenhouse has no area-wide search; you list the employers instead.
1. `cp data/greenhouse_boards.example.txt data/greenhouse_boards.txt`
2. Add employers' **board tokens**, one per line. A token is the last part of a careers-page address such as
   `boards.greenhouse.io/<token>` or `job-boards.greenhouse.io/<token>`. Add only employers that hire in the Orlando area.
3. Run it:
   ```bash
   python -m laboriq ingest-greenhouse
   ```

It keeps only jobs whose location mentions an Orlando-area town **and** whose title matches one of the ten occupations
(it prints how many it skipped). Dates: Greenhouse's `first_published` is used when present; otherwise the date LABORIQ first
saw the job, and that first-seen date is kept on later runs. Coverage is limited to employers on your list who use Greenhouse,
and titles outside the ten phrase lists (e.g. "Backend Engineer") are skipped. Check Greenhouse's and each employer's terms.

### 3B. Adzuna (needs a key)

1. Create a free account at [developer.adzuna.com](https://developer.adzuna.com/) and get an App ID and App Key.
2. Create your private settings file and paste the keys in (`.env` is git-ignored — never share it):
   ```bash
   cp .env.example .env
   ```
3. Do a small first collection (about 20 API calls):
   ```bash
   python -m laboriq ingest-adzuna --pages 2
   ```
4. In the dashboard sidebar choose **My collected data**.

**Important:** Adzuna returns *currently live* postings. One collection gives you a snapshot, not a history, and older
weeks will be undercounted. For forecasting, **repeat the collection weekly** (e.g. every Monday) for at least 52 weeks.
Postings are de-duplicated by id, so re-running is safe. Check Adzuna's terms and daily call limits.

Raw responses are saved in `data/raw/`; `python -m laboriq rebuild` re-cleans them into the database.

### Run it automatically every day (macOS)

Once step 3 works by hand:

```bash
python -m laboriq schedule                 # preview the schedule (changes nothing)
python -m laboriq schedule --install       # run daily at 07:30 (use --hour/--minute to change)
python -m laboriq schedule --uninstall     # remove it
```

Each day it runs `python -m laboriq daily`, which runs every source you have set up: Adzuna (if keys are in `.env`; about 20 API calls for the
last 3 days) and Greenhouse (if `data/greenhouse_boards.txt` has tokens). One source failing does not stop the other. Duplicates are ignored. Output and errors go to `data/logs/daily.log`. Your keys are read from
`.env` and are not written into the schedule. Notes:

- Your Mac must be on. If it's asleep at 07:30 the job runs when it wakes; if it's powered off that day is missed.
- Do a wider first collection to start: `python -m laboriq ingest-adzuna --max-days-old 30`.
- Daily runs build the weekly history the forecasts need. Expect "experimental" labels until about a year has passed.
- Linux/Windows: schedule `python -m laboriq daily` with cron or Task Scheduler from the project folder.

## 4. Add the benchmark datasets (optional)

```bash
python -m laboriq import-oews  path/to/MSA_M2024_dl.xlsx   # BLS OEWS metro file
python -m laboriq import-onet  path/to/Skills.txt          # O*NET Skills file
```

Download links and details are in [data/README.md](data/README.md). The **Benchmarks** tab fills in afterwards.

## Other commands

```bash
python -m laboriq summary                   # forecast status from your real database
python -m laboriq demo-db                   # write synthetic demo data to a separate demo database
python -m laboriq init-db                   # create an empty database
```

## What you need to do next

1. Verify the SOC crosswalk in `config.py` (my suggested starting point — several groups have no exact SOC code).
2. Get Adzuna keys, run a first collection, then schedule weekly repeats.
3. Download the BLS OEWS metro file and O*NET Skills file and import them.
4. Audit occupation mapping: look at postings classed `other` or `mapping_method = search_query` and refine the title phrases.
5. Record collection dates and dataset versions for your report (see `reports/`).

## Limitations

Job-board postings are a non-random sample, not a count of vacancies or hires. Keyword matching misclassifies some titles
and skills. Many postings omit pay; Adzuna estimated salaries are excluded. BLS SOC codes do not map one-to-one to job
titles, and OEWS is an annual survey. See [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

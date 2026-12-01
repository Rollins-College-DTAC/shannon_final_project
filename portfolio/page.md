<!--
  The web page and its PDF (case-study.pdf). Drafted by Claude from the project's code, README, report and results;
  rewrite anything so it sounds like you. Every number comes from the project's own results; the comment beside
  each one says where. Parts marked REWRITE are the ones to put in your own words.
-->

## At a glance

| | |
|---|---|
| **My role** | <!-- CONFIRM: edit so it is exactly true --> Project owner. I set the requirements, chose the data sources, decided how real and demo data are kept apart, and checked the results. Claude wrote most of the code under my direction. |
| **Built with** | Python, Streamlit, Plotly, scikit-learn, Turso (a hosted SQLite-compatible database), U.S. Bureau of Labor Statistics data, GitHub |
| **Data** | Real: government figures for Orlando jobs, pay, sectors and ten-year projections. Simulated: the job postings, because no postings source was available. A generator invented every posting, so no real person or company is in them. |
| **Timeline** | Fall 2026, part time |

<div class="metrics">
  <div><strong>13,440</strong><span>software developers working in the Orlando metro area, May 2025</span></div>
  <div><strong>+35%</strong><span>projected U.S. job growth for data scientists, 2025 to 2035</span></div>
  <div><strong>64</strong><span>automated tests passing</span></div>
</div>
<!-- source (1): BLS OEWS May 2025 metro file, imported to the Turso table oews_wages, SOC 15-1252 -->
<!-- source (2): BLS Occupational Outlook Handbook, data scientists page, read 2026-12-01 (data/reference/bls_outlook_2025_35.csv) -->
<!-- source (3): pytest full run, 64 passed, 2026-12-01 -->

## The problem

<!-- REWRITE IN YOUR OWN WORDS -->
Anyone choosing a tech career in Orlando needs two answers: which jobs exist here and what they pay, and where demand is heading. Official numbers exist, but they are spread across several websites and file formats. Job postings would show what employers advertise week by week, but I could not get a free source of them. I built a system that brings the official numbers together and can analyze postings once a source is available.

## What I built

[[pipeline]]

The system collects data, cleans it and maps job titles to ten technology occupations, stores it in a hosted database, and shows it in a dashboard with nine tabs. Real government data and synthetic demo data are labeled differently everywhere. Collection can run once a day on a schedule; the schedule is built and tested but not switched on, because no postings source is connected.

## Data and database

Real data: a Bureau of Labor Statistics file with 150,023 rows was filtered to the 617 detailed occupations for the Orlando metro area and stored in Turso. Two small tables of sector growth and ten-year projections are saved as files that record where each row came from and the day I read it. Simulated data: a generator invents 28,409 postings over 104 weeks, with a trend, yearly cycles and noise.
<!-- source: oews import "Stored 617 Orlando OEWS rows"; MSA_M2025_dl.xlsx had 150,023 rows; demo run: 28,409 postings, 104 weeks, seed 7 -->

I chose Turso because it is a hosted database that speaks SQLite, so the same tables work on my laptop and on a deployed app. The code falls back to a local file if Turso is unavailable, and it refuses to mix demo rows with real rows.

## Statistics and anomaly detection

Each week's posting count is compared with the median of the previous 12 weeks, scaled by how much the counts normally vary. A week far from normal is flagged for a person to look at, not treated as proof that something happened.

$$z = \frac{x - \tilde{x}}{\max(1.4826\cdot\text{MAD},\ \sqrt{\tilde{x}})}$$

A week is flagged when the absolute value of z is at least 3.5. The comparison uses only earlier weeks, so it never looks ahead.

## Forecasting

Three models forecast four weeks ahead: a simple baseline that repeats the last four weeks' average, Ridge regression, and a Random Forest. Each is tested on weeks it never saw (a walk-forward test). The rules are built in. Under 16 weeks of history, no forecast is made. Under 52 weeks, every forecast is labeled experimental. A model is called validated only if it beats the baseline by 5% or more.

On the synthetic data, Ridge and Random Forest beat the baseline by about 8% and 9%, and eight of ten occupations came out validated. That is expected, because I built the demo data with a trend and yearly cycle that a model can learn. It says nothing about how well these models would predict real postings.
<!-- source: demo run, mean absolute error across occupations: baseline 6.87, Ridge 6.32, Random Forest 6.23; 8 of 10 validated; synthetic data, seed 7 -->

## Honesty and safety

Passwords and keys stay in a private file that is never uploaded, and error messages never print them. The dashboard shows a red banner whenever synthetic data is on screen. The database refuses to store demo rows and real rows together. Sector figures count net jobs, not job openings, and the ten-year projections are national, so each chart says what it can and cannot show. Automated tests, which use fake servers, check these rules.

## Results

**Real: Orlando today.** Software developers are the largest tech occupation in my set, and network architects are paid the most.

![Bar chart of Orlando tech jobs and median pay by occupation, May 2025](images/occupations-chart.png)
<!-- source: BLS OEWS May 2025, Turso table oews_wages (13,440 jobs and $129,620 for software developers; $156,560 for network architects) -->

**Real: sectors adding jobs.** Education and health services, and professional and business services (which includes computer systems design), added the most jobs in the year to October 2026. This counts net jobs, not openings, and October is preliminary.

![Bar chart of the 12-month change in jobs by Orlando sector, October 2026](images/sectors-chart.png)
<!-- source: BLS Economy at a Glance, Orlando metro, data extracted 2026-12-01 (data/reference/bls_orlando_sectors.csv) -->

**Real: the next ten years.** The Bureau of Labor Statistics projects that data scientists, research scientists and information security analysts grow fastest across the United States. Software developers have by far the most openings, about 106,100 a year. These are national estimates, not forecasts for Orlando.

![Bar chart of projected U.S. job growth by occupation, 2025 to 2035](images/outlook-growth-chart.png)
![Bar chart of average U.S. job openings per year by occupation, 2025 to 2035](images/outlook-openings-chart.png)
<!-- source: BLS Occupational Outlook Handbook, one page per occupation, read 2026-12-01 (data/reference/bls_outlook_2025_35.csv) -->

## What I learned

<!-- REWRITE IN YOUR OWN WORDS -->
Plans change, so build for that. I started by planning around one job-posting source. It was not available, so I made the system work on demo data and brought in real government data instead.

A forecast has to earn trust. I made the software refuse to forecast on short history and call a model validated only if it beats a simple baseline.

Say what the data cannot show. Employment counts and projections are useful, but they are not job ads. What's next is a plan, not a result: connect a real postings source and collect daily for a year.

## AI assistance

<!-- CONFIRM: edit so it is exactly true. Use the AI-assistance section of your README if you have one. -->
I used Claude, an AI assistant from Anthropic, through Claude Code. Claude wrote most of the code and tests, and drafted this page, the slides and my report. I directed the work, supplied the project requirements, made the key decisions, such as using Turso, keeping real and demo data apart, and which official data to use. I also ran the project, checked the numbers against their sources, and edited the writing.

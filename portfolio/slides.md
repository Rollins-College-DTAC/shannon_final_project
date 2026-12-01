<!--
  The Dec 8 deck: about 7 slides for 5 minutes. Slides are separated by a line with only ---.
  Everything after "Note:" is a speaker note: press S during the talk to see notes and a timer.
-->

# LABORIQ

Orlando tech jobs: what exists, what it pays, where it is heading

Shannon Beringer · Rollins College DTAC · Data Analytics with AI

Note:
20 seconds: Hi, I'm Shannon. LABORIQ pulls together real government data on Orlando tech jobs, and tests a forecast that refuses to oversell what the data can support.

---

## The problem

- Choosing a tech career needs two answers: what exists here and what it pays, and where demand is heading
- The data is scattered, and job postings were not available to me

Note:
40 seconds: Official numbers exist, but they sit on several websites in different formats. Job postings would show what employers advertise each week, but I could not get a free source. So I brought the real numbers together and built the system to analyze postings once a source exists.

---

## What I built

[[pipeline]]

Real data and demo data are labeled differently everywhere.

Note:
45 seconds: Left to right. Data comes in from government files and job-board sources. It is cleaned, and titles are mapped to ten tech occupations. It is stored in Turso, a hosted database. Then weekly statistics, flags for unusual weeks, and four-week forecasts. The dashboard shows everything, and a red banner appears whenever the data is synthetic.

---

## Live demo

Run it: streamlit run app.py

![Orlando tech jobs and median pay by occupation, a backup if the demo fails](images/occupations-chart.png)

Note:
75 seconds: Open the dashboard. Show the red banner on the demo data. Click Benchmarks, then Sectors, then Outlook, which are real data. Then the forecast tab, and point out the status label. The chart on this slide is the backup if my laptop fails.

---

## A forecast must earn trust

$$\text{improvement} = 1 - \frac{\text{MAE}_{model}}{\text{MAE}_{baseline}}$$

Demo data: Ridge 1 − 6.32 / 6.87 = 8.0%. A model is called validated only at 5% or more.

Note:
40 seconds: MAE is the average miss in postings per week. A model is validated only if it beats the simple baseline by five percent. On my demo data it does, but I built that data with a trend, so this shows the machinery works, not that real forecasts would.

---

## Results

<div class="metrics">
  <div><strong>13,440</strong><span>software developers in Orlando, May 2025</span></div>
  <div><strong>+35%</strong><span>projected U.S. growth, data scientists, 2025 to 2035</span></div>
  <div><strong>106,100</strong><span>U.S. software developer openings per year</span></div>
</div>
<!-- source (1): BLS OEWS May 2025, Turso table oews_wages, SOC 15-1252 -->
<!-- source (2) and (3): BLS Occupational Outlook Handbook, read 2026-12-01 (data/reference/bls_outlook_2025_35.csv) -->

Note:
40 seconds: Three real numbers. About thirteen thousand four hundred software developers work in the Orlando area, from the BLS survey. Nationally, data scientists are projected to grow thirty-five percent, and software developers have about one hundred six thousand openings a year. The last two are national projections, not Orlando forecasts.

---

## What I learned

- Plans change: no postings source, so I used real government data
- Say what the data cannot show

<!-- REWRITE IN YOUR OWN WORDS -->
Portfolio: rollins-college-dtac.github.io/shannon_final_project · Code: github.com/Rollins-College-DTAC/shannon_final_project

Note:
20 seconds: Two lessons. Plans change, so build for that. And always say what the data cannot show. Thank you, and I'm happy to take questions.

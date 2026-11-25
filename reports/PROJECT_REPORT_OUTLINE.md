# LABORIQ capstone report outline

1. **Executive summary** — Orlando–Kissimmee–Sanford scope, purpose, and key verified findings (populate only after real collection).
2. **Problem and questions** — What technology roles are advertised, how do counts and stated salary ranges vary, and what can the available history support?
3. **Scope** — software developer, data analyst, data scientist, data engineer, cybersecurity analyst, systems administrator, network engineer, cloud engineer, IT project manager, AI/ML engineer.
4. **Sources and coverage** — Adzuna collection dates/pages/query/location; BLS OEWS release and geography; O*NET release; source licenses and known coverage gaps.
5. **Data workflow** — raw JSON, cleaning, deduplication, title mapping, missing salary treatment, SQLite/CSV schema. Include a mapping audit and exclusions.
6. **Methods** — descriptive statistics, weekly aggregation, robust z-score anomaly flags (IsolationForest as second opinion), walk-forward 4-week evaluation, moving-average baseline, Ridge and Random Forest. Explain feature construction and prevent future-data leakage.
7. **Results** — tables/plots from real data only; distinguish counts of collected postings from total labor demand. Mark synthetic results as software-demo-only.
8. **Forecast evaluation** — MAE/RMSE by occupation/model, dates in train/test, comparison to naive baseline, uncertainty, and why short histories cannot establish stable predictive performance.
9. **Limitations and ethics** — convenience sample, duplicates/reposts, title ambiguity, API changes/limits, geographic mismatch, salary reporting bias, small samples, changing market conditions, privacy/licensing.
10. **Conclusion and next steps** — cautious interpretation, improved crosswalk/longitudinal collection plan.
11. **Reproducibility appendix** — environment, run commands, retrieval metadata, transformations, tests.

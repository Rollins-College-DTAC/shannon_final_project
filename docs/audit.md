# Project audit: LABORIQ (shannon_final_project)

2026-12-01 · checked with the final-project-audit skill · 7 days to final presentations

Names and status only: this file never holds a key, a token or a URL that contains one.

## Where things stand

| Area | Status | In one line |
|---|---|---|
| Safety: no keys in Git | ✅ | `.env` and `.streamlit/secrets.toml` are git-ignored; no keys anywhere in Git history. |
| Runs on my computer | ✅ | 58 automated tests pass; dashboard runs on demo data with no keys. (The audit's own local run was skipped because `uv` is not installed; the project uses `pip` and `requirements.txt`.) |
| On GitHub, public, pushed | ✅ | Repository is public and everything committed is on GitHub. |
| Streamlit Cloud app loads | ⚠️ | `app.py` and `requirements.txt` are in place, but the app has not been deployed or checked online, and its address is not recorded. |
| Keys work (laptop and Streamlit) | ⚠️ | `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` connected live on the laptop. Streamlit's Secrets box not checked. `ANTHROPIC_API_KEY` is not set (the project does not call Claude). |
| GitHub Actions (if used) | n/a | No workflows; the project does not need one. |
| Class-standard key names | ✅ | Every key uses the class standard name. |

Live app: not deployed yet

## What works

- The database is Turso (hosted), connected and verified live, with a local SQLite fallback if the keys are missing.
- The dashboard runs with clearly labeled synthetic demo data and needs no API keys.
- 58 automated tests pass, including tests that exercise the Turso code against a mock server.
- Secrets are protected: `.env` is ignored, nothing sensitive is in Git history, and error messages never print keys.
- The project is on GitHub with a clean history, and a full report draft is in `reports/`.

## Fixed today

- `.streamlit/secrets.toml` added to `.gitignore`: keeps Streamlit's keys from ever being uploaded.
- GitHub now has `.gitignore` and `.env.example`, and the stray `.DS_Store` is gone: `.gitignore` is what protects `.env` in a public repository.
- Database moved from SQLite to Turso, verified with a live connection: matches the class's standard database and lets a deployed app keep its data.
- Missing install step added to the README: command-line tools need `pip install -e .` once.

## Still to do before December 8

1. Fill in the placeholders in `reports/PROJECT_REPORT_DRAFT.md` (author, course, date, and the Turso live-test date) (about 10 minutes).
2. If the instructor expects a live app: deploy to Streamlit Cloud, paste the two Turso names and values into Settings → Secrets, then write the app address down (about 15 minutes).
3. Optional: add the setup check page so the deployed app can confirm its own keys (about 20 minutes).

## Waiting on someone else

- Instructor: does the project need a Claude key (`ANTHROPIC_API_KEY`)? LABORIQ does not call Claude, so it is not set.
- Instructor: confirm that the audit's "project doesn't list argparse / base64 / contextlib / datetime / html" items can be ignored. These are all built into Python and need no installing. The audit's "uv isn't installed" item also appears; the project uses `pip` and `requirements.txt`, which Streamlit accepts.

## Progress

LABORIQ was built to its own specification (Orlando technology occupations, Turso database, weekly statistics, anomaly detection, four-week forecasts, Streamlit and Plotly dashboard) rather than the class BINGO card, so milestone and BINGO counts are not tracked here.

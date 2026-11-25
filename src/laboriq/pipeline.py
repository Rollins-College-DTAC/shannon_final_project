"""Cleaning: turn raw posting dicts into a tidy, de-duplicated DataFrame."""
from __future__ import annotations

import json
import re

import pandas as pd

from .config import DATA, OCCUPATIONS
from .db import POSTING_COLUMNS, now_utc, upsert_postings


def map_occupation(title) -> str:
    """Match a job title to one of the ten groups using whole-phrase keyword matching.

    Returns "other" when nothing matches. Keyword matching is simple and imperfect; audit it.
    """
    text = (title or "").lower()
    for key, phrases in OCCUPATIONS.items():
        if any(re.search(r"\b" + re.escape(p) + r"\b", text) for p in phrases):
            return key
    return "other"


def _display_name(value) -> str:
    """Adzuna nests names like {"display_name": "..."}; flatten that."""
    if isinstance(value, dict):
        return str(value.get("display_name", "") or "")
    return str(value or "")


def normalize(records, source="adzuna", retrieved_at=None) -> pd.DataFrame:
    """Clean raw records.

    Steps: flatten nested fields, classify occupation, parse dates, make salaries numeric
    (negative values become missing), drop empty titles, and drop duplicate ids.
    Salaries are never guessed or filled in.
    """
    retrieved_at = retrieved_at or now_utc()
    rows = []
    for r in records:
        title = str(r.get("title") or r.get("job_title") or "").strip()
        occupation = map_occupation(title)
        method = "title_keywords"
        if occupation == "other" and r.get("search_occupation") in OCCUPATIONS:
            occupation, method = r["search_occupation"], "search_query"   # fallback only
        elif occupation == "other":
            method = "unmatched"
        company = _display_name(r.get("company"))
        created = str(r.get("created") or r.get("date") or "")[:10]
        rows.append({
            "id": str(r.get("id") or r.get("redirect_url") or r.get("url") or f"{title}|{company}|{created}"),
            "title": title,
            "occupation": occupation,
            "mapping_method": method,
            "company": company,
            "location": _display_name(r.get("location")),
            "created": created,
            "salary_min": r.get("salary_min"),
            "salary_max": r.get("salary_max"),
            "salary_is_predicted": 1 if str(r.get("salary_is_predicted", "0")) in {"1", "True", "true"} else 0,
            "description": r.get("description") or "",
            "source": source if not r.get("is_demo") else "synthetic_demo",
            "is_demo": bool(r.get("is_demo", False)),
            "retrieved_at": retrieved_at,
        })
    cols = [c for c in POSTING_COLUMNS if c != "week_start"]
    df = pd.DataFrame(rows, columns=cols)
    if df.empty:
        df["week_start"] = pd.Series(dtype="object")
        return df[POSTING_COLUMNS]

    df = df[df["title"].ne("")].drop_duplicates(subset=["id"]).copy()
    dates = pd.to_datetime(df["created"], errors="coerce")
    df = df[dates.notna()].copy()
    dates = dates[dates.notna()]
    df["created"] = dates.dt.strftime("%Y-%m-%d")
    # Weeks run Monday-Sunday and are labeled by their Monday.
    df["week_start"] = (dates - pd.to_timedelta(dates.dt.weekday, unit="D")).dt.strftime("%Y-%m-%d")
    for col in ["salary_min", "salary_max"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
        df.loc[df[col] <= 0, col] = float("nan")
    return df[POSTING_COLUMNS].reset_index(drop=True)


def rebuild_from_raw(db_path=None) -> int:
    """Re-clean every archived Adzuna/Greenhouse JSON file in data/raw/ and load it into SQLite."""
    total = 0
    paths = sorted(list((DATA / "raw").glob("adzuna_*.json")) + list((DATA / "raw").glob("greenhouse_*.json")))
    for path in paths:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        records = payload.get("records", [])
        df = normalize(records, source=payload.get("source", "adzuna"), retrieved_at=payload.get("retrieved_at"))
        total += upsert_postings(df, db_path)
    return total

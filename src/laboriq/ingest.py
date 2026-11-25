"""Adzuna job-posting collection. Raw responses are archived as JSON before cleaning."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone

import requests

from .config import ADZUNA_DISTANCE_KM, ADZUNA_LOCATION, DATA, OCCUPATIONS

API_URL = "https://api.adzuna.com/v1/api/jobs/us/search/{page}"


class IngestionError(RuntimeError):
    """Raised for missing credentials, network problems or bad API responses."""


def get_credentials(app_id=None, app_key=None):
    """Read credentials from arguments or environment variables (never hard-coded)."""
    app_id = app_id or os.getenv("ADZUNA_APP_ID")
    app_key = app_key or os.getenv("ADZUNA_APP_KEY")
    if not app_id or not app_key:
        raise IngestionError("Missing Adzuna credentials. Copy .env.example to .env and set "
                             "ADZUNA_APP_ID and ADZUNA_APP_KEY.")
    return app_id, app_key


def fetch_query(term, app_id, app_key, location=ADZUNA_LOCATION, distance_km=ADZUNA_DISTANCE_KM,
                pages=2, results_per_page=50, max_days_old=None, pause=0.5, session=None):
    """Fetch up to `pages` pages of postings for ONE exact job-title phrase."""
    if not 1 <= pages <= 20:
        raise ValueError("pages must be between 1 and 20")
    http = session or requests
    out = []
    for page in range(1, pages + 1):
        params = {"app_id": app_id, "app_key": app_key, "what_phrase": term, "where": location,
                  "distance": distance_km, "results_per_page": min(max(1, results_per_page), 50),
                  "sort_by": "date", "content-type": "application/json"}
        if max_days_old:
            params["max_days_old"] = max_days_old
        try:
            resp = http.get(API_URL.format(page=page), params=params, timeout=30)
            if resp.status_code == 429:
                raise IngestionError("Adzuna rate limit reached (HTTP 429). Wait and try again later.")
            resp.raise_for_status()
            payload = resp.json()
        except requests.RequestException as exc:
            # Message deliberately excludes the URL so credentials are never printed.
            raise IngestionError(f"Adzuna request failed for '{term}': {type(exc).__name__}") from exc
        except ValueError as exc:
            raise IngestionError("Adzuna returned invalid JSON") from exc
        results = payload.get("results", [])
        out.extend(results)
        if len(results) < params["results_per_page"]:
            break
        time.sleep(max(0, pause))
    return out


def collect_all(app_id=None, app_key=None, occupations=None, terms_per_occupation=1, pages=2,
                max_days_old=None, pause=0.5, session=None, save_raw=True):
    """Search every occupation and return records tagged with `search_occupation`.

    API budget: calls = occupations x terms_per_occupation x pages (at most). Start small.
    """
    app_id, app_key = get_credentials(app_id, app_key)
    occupations = occupations or list(OCCUPATIONS)
    records = []
    for occ in occupations:
        for term in OCCUPATIONS[occ][:terms_per_occupation]:
            for rec in fetch_query(term, app_id, app_key, pages=pages, max_days_old=max_days_old,
                                   pause=pause, session=session):
                rec["search_occupation"] = occ
                rec["search_term"] = term
                records.append(rec)
            time.sleep(max(0, pause))
    if save_raw:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        folder = DATA / "raw"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"adzuna_{stamp}.json").write_text(
            json.dumps({"source": "adzuna", "retrieved_at": stamp, "location": ADZUNA_LOCATION,
                        "records": records}, indent=1), encoding="utf-8")
    return records

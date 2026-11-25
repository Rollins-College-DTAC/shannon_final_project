"""Greenhouse Job Board collection (public API, no key needed).

Greenhouse has no metro-wide search. Instead each employer that uses Greenhouse has a
"board token" (the slug in boards.greenhouse.io/<token>). You list the tokens of the
employers you want in data/greenhouse_boards.txt; this module downloads each board,
keeps only Orlando-area jobs whose titles match one of the ten occupations, and hands
them to the normal cleaning pipeline.
"""
from __future__ import annotations

import html
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from .config import DATA, GREENHOUSE_BOARDS_FILE, GREENHOUSE_LOCATION_TERMS
from .db import connect
from .pipeline import map_occupation

API_URL = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
MAX_BOARDS = 200
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")   # tokens go into a URL, so allow only safe characters
_TAG_RE = re.compile(r"<[^>]+>")
HEADERS = {"User-Agent": "LABORIQ-research/0.2"}


class GreenhouseError(RuntimeError):
    """Raised for bad token files or unexpected API behavior."""


def read_board_tokens(path=None) -> list:
    """Read board tokens from a text file: one per line, '#' starts a comment."""
    path = Path(path or GREENHOUSE_BOARDS_FILE)
    if not path.exists():
        return []
    tokens = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        token = line.split("#", 1)[0].strip()
        if not token:
            continue
        if not _TOKEN_RE.match(token):
            raise GreenhouseError(f"{path.name} line {n}: '{token}' is not a valid board token "
                                  "(use only the part after boards.greenhouse.io/).")
        if token not in tokens:
            tokens.append(token)
    if len(tokens) > MAX_BOARDS:
        raise GreenhouseError(f"Too many boards ({len(tokens)}); limit is {MAX_BOARDS}.")
    return tokens


def clean_html(text) -> str:
    """Greenhouse returns descriptions as HTML-escaped HTML; turn that into plain text."""
    text = html.unescape(str(text or ""))
    text = _TAG_RE.sub(" ", html.unescape(text))   # unescape twice: content is often double-encoded
    return re.sub(r"\s+", " ", text).strip()


def is_local(location_name, terms=GREENHOUSE_LOCATION_TERMS) -> bool:
    """True if the job's location text mentions an Orlando-area place."""
    name = (location_name or "").lower()
    return any(re.search(r"\b" + re.escape(t.lower()) + r"\b", name) for t in terms)


def fetch_board(token, session=None, timeout=30):
    """Download one board's jobs (with descriptions). Returns None if the board does not exist."""
    http = session or requests
    try:
        resp = http.get(API_URL.format(token=token), params={"content": "true"}, headers=HEADERS, timeout=timeout)
        if resp.status_code == 404:
            return None
        if resp.status_code == 429:
            raise GreenhouseError("Greenhouse rate limit reached (HTTP 429). Wait and try again later.")
        resp.raise_for_status()
        payload = resp.json()
    except requests.RequestException as exc:
        raise GreenhouseError(f"Greenhouse request failed for board '{token}': {type(exc).__name__}") from exc
    except ValueError as exc:
        raise GreenhouseError(f"Greenhouse returned invalid JSON for board '{token}'") from exc
    return payload.get("jobs", []) if isinstance(payload, dict) else []


def to_record(job, token, today):
    """Convert a Greenhouse job into the dict shape `pipeline.normalize` understands.

    Date rule: use Greenhouse's `first_published` when present; otherwise the date we first
    saw the job (`today`). Greenhouse's `updated_at` is NOT used - it changes on every edit.
    """
    location = (job.get("location") or {}).get("name", "")
    first_published = str(job.get("first_published") or "")[:10]
    return {
        "id": f"gh-{token}-{job.get('id')}",
        "title": job.get("title", ""),
        "company": token,
        "location": location,
        "created": first_published or today,
        "description": clean_html(job.get("content")),
        "redirect_url": job.get("absolute_url", ""),
    }


def keep_first_seen(records, db_path=None) -> int:
    """For jobs already in the database, keep the date we first saw them.

    Without this, a daily run would give every unchanged job a new 'created' date and the
    weekly counts would pile up on the most recent week. Returns how many were adjusted.
    """
    ids = [r["id"] for r in records]
    if not ids:
        return 0
    existing = {}
    with connect(db_path) as con:
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            marks = ",".join("?" * len(chunk))
            for pid, created in con.execute(f"SELECT id, created FROM job_postings WHERE id IN ({marks})", chunk):
                existing[pid] = created
    changed = 0
    for r in records:
        if r["id"] in existing and existing[r["id"]] and r["created"] != existing[r["id"]]:
            r["created"] = existing[r["id"]]
            changed += 1
    return changed


def collect_all(tokens=None, session=None, pause=1.0, save_raw=True, db_path=None, today=None):
    """Download every listed board and return (records, stats).

    Only Orlando-area jobs whose titles match one of the ten occupations are kept; the stats
    say how many were skipped and which boards could not be found.
    """
    tokens = tokens if tokens is not None else read_board_tokens()
    if not tokens:
        raise GreenhouseError(f"No board tokens found. Add some to {GREENHOUSE_BOARDS_FILE.name} "
                              "(see data/greenhouse_boards.example.txt).")
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    records, missing = [], []
    stats = {"boards": len(tokens), "jobs_seen": 0, "not_local": 0, "not_tech_title": 0}
    for i, token in enumerate(tokens):
        jobs = fetch_board(token, session=session)
        if jobs is None:
            missing.append(token)
            continue
        for job in jobs:
            stats["jobs_seen"] += 1
            if not is_local((job.get("location") or {}).get("name")):
                stats["not_local"] += 1
            elif map_occupation(job.get("title")) == "other":
                stats["not_tech_title"] += 1
            else:
                records.append(to_record(job, token, today))
        if i < len(tokens) - 1:
            time.sleep(max(0, pause))
    stats["kept"] = len(records)
    stats["boards_not_found"] = missing
    stats["dates_kept_from_earlier_runs"] = keep_first_seen(records, db_path)
    if save_raw:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        folder = DATA / "raw"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"greenhouse_{stamp}.json").write_text(
            json.dumps({"source": "greenhouse", "retrieved_at": stamp, "stats": stats, "records": records}, indent=1),
            encoding="utf-8")
    return records, stats

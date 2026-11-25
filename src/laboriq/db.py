"""SQLite storage. One small file database holds postings, benchmarks and run logs."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .config import DEFAULT_DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS job_postings (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    occupation TEXT NOT NULL,
    mapping_method TEXT,
    company TEXT,
    location TEXT,
    created TEXT,
    week_start TEXT,
    salary_min REAL,
    salary_max REAL,
    salary_is_predicted INTEGER DEFAULT 0,
    description TEXT,
    source TEXT,
    is_demo INTEGER DEFAULT 0,
    retrieved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_postings_week ON job_postings(week_start, occupation);

CREATE TABLE IF NOT EXISTS oews_wages (
    soc_code TEXT, occupation_title TEXT, area_code TEXT, area_title TEXT,
    employment REAL, annual_median_wage REAL, hourly_median_wage REAL,
    reference_year TEXT, source_file TEXT, imported_at TEXT,
    PRIMARY KEY (soc_code, area_code, reference_year)
);

CREATE TABLE IF NOT EXISTS onet_skills (
    soc_code TEXT, occupation_title TEXT, skill TEXT,
    importance REAL, level REAL, source_file TEXT, imported_at TEXT,
    PRIMARY KEY (soc_code, skill)
);

CREATE TABLE IF NOT EXISTS collection_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT, detail TEXT, records_fetched INTEGER, started_at TEXT
);
"""

POSTING_COLUMNS = [
    "id", "title", "occupation", "mapping_method", "company", "location", "created",
    "week_start", "salary_min", "salary_max", "salary_is_predicted", "description",
    "source", "is_demo", "retrieved_at",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def connect(db_path=None):
    """Open the database (creating folders and tables if needed) and commit on exit."""
    path = Path(db_path or DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    try:
        con.executescript(SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()


def _clean(value):
    """Convert pandas NA/NaN to None so SQLite stores NULL."""
    return None if pd.isna(value) else value


def upsert_postings(df: pd.DataFrame, db_path=None) -> int:
    """Insert or update postings by id. Demo rows are refused in the real database."""
    if df.empty:
        return 0
    target = Path(db_path or DEFAULT_DB)
    if df["is_demo"].astype(bool).any() and target.resolve() == Path(DEFAULT_DB).resolve():
        raise ValueError("Refusing to write synthetic demo rows into the real database. "
                         "Use a different db_path (see `laboriq demo-db`).")
    rows = [tuple(_clean(r[c]) for c in POSTING_COLUMNS) for r in df.to_dict("records")]
    marks = ",".join("?" * len(POSTING_COLUMNS))
    with connect(target) as con:
        con.executemany(f"INSERT OR REPLACE INTO job_postings ({','.join(POSTING_COLUMNS)}) VALUES ({marks})", rows)
    return len(rows)


def load_postings(db_path=None) -> pd.DataFrame:
    """Return all postings (empty DataFrame if the database does not exist yet)."""
    path = Path(db_path or DEFAULT_DB)
    if not path.exists():
        return pd.DataFrame(columns=POSTING_COLUMNS)
    with connect(path) as con:
        df = pd.read_sql_query("SELECT * FROM job_postings", con)
    df["is_demo"] = df["is_demo"].astype(bool)
    return df


def load_table(name: str, db_path=None) -> pd.DataFrame:
    """Read one of the benchmark tables; empty DataFrame if missing."""
    if name not in {"oews_wages", "onet_skills", "collection_runs"}:
        raise ValueError(f"Unknown table: {name}")
    path = Path(db_path or DEFAULT_DB)
    if not path.exists():
        return pd.DataFrame()
    with connect(path) as con:
        return pd.read_sql_query(f"SELECT * FROM {name}", con)


def replace_rows(table: str, df: pd.DataFrame, db_path=None) -> int:
    """Insert benchmark rows, replacing any with the same primary key."""
    if table not in {"oews_wages", "onet_skills"}:
        raise ValueError(f"Unknown table: {table}")
    if df.empty:
        return 0
    cols = list(df.columns)
    marks = ",".join("?" * len(cols))
    rows = [tuple(_clean(v) for v in r) for r in df.itertuples(index=False, name=None)]
    with connect(db_path) as con:
        con.executemany(f"INSERT OR REPLACE INTO {table} ({','.join(cols)}) VALUES ({marks})", rows)
    return len(rows)


def log_run(source: str, detail: str, records: int, db_path=None) -> None:
    with connect(db_path) as con:
        con.execute("INSERT INTO collection_runs (source, detail, records_fetched, started_at) VALUES (?,?,?,?)",
                    (source, detail, records, now_utc()))

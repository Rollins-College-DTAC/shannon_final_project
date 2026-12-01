"""Database layer: Turso (hosted, SQLite-compatible) when configured, otherwise a local SQLite file.

Turso is used automatically when BOTH environment variables are set:
    TURSO_DATABASE_URL   (looks like libsql://your-db-your-org.turso.io)
    TURSO_AUTH_TOKEN
Locally they come from your git-ignored .env file; on Streamlit Cloud from the Secrets box.
The tables are identical in both cases, so the rest of the project does not care which is used.

Turso is reached over its plain HTTPS interface (POST /v2/pipeline), so no compiled library
is needed. Credentials are never printed or included in error messages.
"""
from __future__ import annotations

import base64
import math
import numbers
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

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

BATCH_ROWS = 200          # rows per Turso request (a transaction must finish within ~5 seconds)
TURSO_TIMEOUT = 30        # seconds
_turso_session = None     # tests replace this with a fake; None means use `requests`
_schema_ready = set()     # Turso URLs whose tables were already created in this process


class TursoError(RuntimeError):
    """Problems talking to Turso (bad settings, rejected login, SQL errors, network)."""


# ---- Turso settings ----------------------------------------------------------------------------
def turso_settings():
    """Return (https_url, token) if both settings exist, else None."""
    url = (os.getenv("TURSO_DATABASE_URL") or "").strip()
    token = (os.getenv("TURSO_AUTH_TOKEN") or "").strip()
    if not url or not token:
        return None
    for prefix in ("libsql://", "turso://"):
        if url.startswith(prefix):
            url = "https://" + url[len(prefix):]
    if not url.startswith("https://"):
        raise TursoError("TURSO_DATABASE_URL must start with libsql:// (or https://).")
    return url.rstrip("/"), token


def turso_configured() -> bool:
    return turso_settings() is not None


def backend_name(db_path=None) -> str:
    """Human-readable name of the database that calls with this db_path will use."""
    if db_path is None and turso_configured():
        return "Turso (hosted)"
    return "local SQLite file"


# ---- A tiny Turso client that behaves like the parts of sqlite3 this project uses ------------------
def _encode(value) -> dict:
    if value is None or value is pd.NA:
        return {"type": "null"}
    if isinstance(value, (bool, numbers.Integral)):
        return {"type": "integer", "value": str(int(value))}
    if isinstance(value, numbers.Real):
        return {"type": "null"} if math.isnan(float(value)) else {"type": "float", "value": float(value)}
    if isinstance(value, (bytes, bytearray)):
        return {"type": "blob", "base64": base64.b64encode(bytes(value)).decode()}
    return {"type": "text", "value": str(value)}


def _decode(cell):
    kind = cell.get("type")
    if kind == "null":
        return None
    if kind == "integer":
        return int(cell["value"])
    if kind == "float":
        return float(cell["value"])
    if kind == "blob":
        return base64.b64decode(cell.get("base64", ""))
    return cell.get("value")


class TursoCursor:
    """Result of one statement: iterable rows plus column names."""

    def __init__(self, columns=(), rows=(), rowcount=0):
        self.description = [(c, None, None, None, None, None, None) for c in columns]
        self._rows = [tuple(r) for r in rows]
        self.rowcount = rowcount

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def __iter__(self):
        return iter(self._rows)


class TursoConnection:
    """Minimal sqlite3-like connection (execute / executemany / executescript) over Turso's HTTPS API."""

    def __init__(self, base_url, token, session=None):
        self._url = base_url + "/v2/pipeline"
        self._headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        self._http = session or requests

    def _pipeline(self, statements):
        """Send statements on one connection; returns one result dict per statement."""
        body = {"requests": [{"type": "execute", "stmt": s} for s in statements] + [{"type": "close"}]}
        try:
            resp = self._http.post(self._url, json=body, headers=self._headers, timeout=TURSO_TIMEOUT)
            if resp.status_code in (401, 403):
                raise TursoError("Turso rejected the login (HTTP %d). Check TURSO_AUTH_TOKEN and that it "
                                 "belongs to this database." % resp.status_code)
            if resp.status_code == 404:
                raise TursoError("Turso database not found (HTTP 404). Check TURSO_DATABASE_URL.")
            resp.raise_for_status()
            payload = resp.json()
        except requests.RequestException as exc:   # the message omits the URL on purpose
            raise TursoError(f"Could not reach Turso ({type(exc).__name__}).") from exc
        except ValueError as exc:
            raise TursoError("Turso returned an unreadable response.") from exc
        results = []
        for item in payload.get("results", [])[:len(statements)]:
            if item.get("type") == "error":
                message = (item.get("error") or {}).get("message", "unknown error")
                raise TursoError(f"Turso SQL error: {message}")
            results.append(item["response"]["result"])
        return results

    @staticmethod
    def _stmt(sql, params=()):
        stmt = {"sql": sql}
        if params:
            stmt["args"] = [_encode(p) for p in params]
        return stmt

    def execute(self, sql, params=()):
        result = self._pipeline([self._stmt(sql, tuple(params))])[0]
        cols = [c.get("name") for c in result.get("cols", [])]
        rows = [[_decode(cell) for cell in row] for row in result.get("rows", [])]
        return TursoCursor(cols, rows, result.get("affected_row_count", 0))

    def executemany(self, sql, seq_of_params):
        """Run one statement for many rows, in transactions of BATCH_ROWS rows each."""
        rows = list(seq_of_params)
        for i in range(0, len(rows), BATCH_ROWS):
            chunk = rows[i:i + BATCH_ROWS]
            statements = ([{"sql": "BEGIN"}] + [self._stmt(sql, tuple(p)) for p in chunk] + [{"sql": "COMMIT"}])
            self._pipeline(statements)
        return TursoCursor()

    def executescript(self, script):
        statements = [{"sql": part.strip()} for part in script.split(";") if part.strip()]
        self._pipeline(statements)

    def commit(self):          # every statement is already committed
        pass

    def close(self):
        pass


# ---- Connections ------------------------------------------------------------------------------------
@contextmanager
def connect(db_path=None):
    """Open the right database and make sure the tables exist.

    db_path=None -> Turso if configured, otherwise the default local SQLite file.
    An explicit db_path always means a local SQLite file (used for demo databases and tests).
    """
    if db_path is None:
        settings = turso_settings()
        if settings:
            url, token = settings
            con = TursoConnection(url, token, session=_turso_session)
            if url not in _schema_ready:
                con.executescript(SCHEMA)
                _schema_ready.add(url)
            yield con
            return
    path = Path(db_path or DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    try:
        con.executescript(SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()


def query_df(con, sql, params=()) -> pd.DataFrame:
    """Run a SELECT on either kind of connection and return a DataFrame."""
    cur = con.execute(sql, tuple(params))
    columns = [d[0] for d in cur.description]
    return pd.DataFrame(cur.fetchall(), columns=columns)


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean(value):
    """Convert pandas NA/NaN to None so the database stores NULL."""
    return None if pd.isna(value) else value


def _is_real_target(db_path) -> bool:
    """True for Turso and for the default real SQLite file (not for demo/test databases)."""
    return db_path is None or Path(db_path).resolve() == Path(DEFAULT_DB).resolve()


def _count(con, is_demo: int) -> int:
    return int(con.execute("SELECT COUNT(*) FROM job_postings WHERE is_demo = ?", (is_demo,)).fetchone()[0])


# ---- Postings -------------------------------------------------------------------------------------------
def upsert_postings(df: pd.DataFrame, db_path=None, allow_demo=False) -> int:
    """Insert or update postings by id.

    Safety rules for the real database (Turso or the default SQLite file):
      * synthetic demo rows are refused unless allow_demo=True (used only by `demo-turso`);
      * demo rows and real rows are never mixed: loading one kind is refused while the other is present.
    """
    if df.empty:
        return 0
    has_demo = bool(df["is_demo"].astype(bool).any())
    has_real = bool((~df["is_demo"].astype(bool)).any())
    real_target = _is_real_target(db_path)
    if has_demo and real_target and not allow_demo:
        raise ValueError("Refusing to write synthetic demo rows into the real database. "
                         "Use `python -m laboriq demo-db` (separate file) or `demo-turso`.")
    rows = [tuple(_clean(r[c]) for c in POSTING_COLUMNS) for r in df.to_dict("records")]
    marks = ",".join("?" * len(POSTING_COLUMNS))
    with connect(db_path) as con:
        if real_target:
            if has_real and _count(con, 1) > 0:
                raise ValueError("The database currently holds synthetic demo data. Remove it first with "
                                 "`python -m laboriq clear-demo`, then load real data.")
            if has_demo and _count(con, 0) > 0:
                raise ValueError("The database holds real data; synthetic demo rows will not be mixed in.")
        con.executemany(f"INSERT OR REPLACE INTO job_postings ({','.join(POSTING_COLUMNS)}) VALUES ({marks})", rows)
    return len(rows)


def clear_demo_rows(db_path=None) -> int:
    """Delete ONLY synthetic demo rows (is_demo = 1). Real rows are never touched."""
    with connect(db_path) as con:
        n = _count(con, 1)
        con.execute("DELETE FROM job_postings WHERE is_demo = 1")
    return n


def load_postings(db_path=None) -> pd.DataFrame:
    """Return all postings (empty DataFrame if a local database file does not exist yet)."""
    if not (db_path is None and turso_configured()):
        if not Path(db_path or DEFAULT_DB).exists():
            return pd.DataFrame(columns=POSTING_COLUMNS)
    with connect(db_path) as con:
        df = query_df(con, "SELECT * FROM job_postings")
    df["is_demo"] = df["is_demo"].astype(bool)
    return df


def load_table(name: str, db_path=None) -> pd.DataFrame:
    """Read one of the benchmark tables; empty DataFrame if missing."""
    if name not in {"oews_wages", "onet_skills", "collection_runs"}:
        raise ValueError(f"Unknown table: {name}")
    if not (db_path is None and turso_configured()):
        if not Path(db_path or DEFAULT_DB).exists():
            return pd.DataFrame()
    with connect(db_path) as con:
        return query_df(con, f"SELECT * FROM {name}")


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


def check_connection(db_path=None) -> dict:
    """Connectivity test used by `check-turso`: returns status facts only, never credentials."""
    with connect(db_path) as con:
        cur = con.execute("SELECT 1")
        ok = cur.fetchone()[0] == 1
        postings = int(con.execute("SELECT COUNT(*) FROM job_postings").fetchone()[0])
        demo = _count(con, 1)
    return {"backend": backend_name(db_path), "reachable": ok, "postings": postings, "demo_rows": demo}

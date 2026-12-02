"""Turso support, tested against a fake server that follows Turso's documented HTTP format
(POST /v2/pipeline) and is backed by a throwaway in-memory SQLite database."""
import sqlite3

import pandas as pd
import pytest
import requests

from laboriq import cli, db
from laboriq.benchmarks import load_oews
from laboriq.pipeline import normalize

URL, TOKEN = "libsql://test-db-myorg.turso.io", "good-token-123"


def _enc(v):
    if v is None:
        return {"type": "null"}
    if isinstance(v, int):
        return {"type": "integer", "value": str(v)}
    if isinstance(v, float):
        return {"type": "float", "value": v}
    return {"type": "text", "value": v}


def _dec(a):
    if a["type"] == "null":
        return None
    if a["type"] == "integer":
        return int(a["value"])
    if a["type"] == "float":
        return float(a["value"])
    return a["value"]


class Resp:
    def __init__(self, payload=None, status=200):
        self.payload, self.status_code = payload, status

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError("boom")


class FakeTurso:
    def __init__(self):
        self.con = sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None)
        self.requests = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.requests.append((url, json, headers))
        if headers.get("Authorization") != f"Bearer {TOKEN}":
            return Resp(status=401)
        results = []
        for r in json["requests"]:
            if r["type"] == "close":
                results.append({"type": "ok", "response": {"type": "close"}})
                continue
            stmt = r["stmt"]
            try:
                cur = self.con.execute(stmt["sql"], [_dec(a) for a in stmt.get("args", [])])
                has_rows = cur.description is not None
                results.append({"type": "ok", "response": {"type": "execute", "result": {
                    "cols": [{"name": d[0], "decltype": None} for d in cur.description] if has_rows else [],
                    "rows": [[_enc(v) for v in row] for row in cur.fetchall()] if has_rows else [],
                    "affected_row_count": max(cur.rowcount, 0), "last_insert_rowid": None}}})
            except sqlite3.Error as exc:
                results.append({"type": "error", "error": {"message": str(exc)}})
                break
        return Resp({"baton": None, "base_url": None, "results": results})


@pytest.fixture
def turso(monkeypatch):
    server = FakeTurso()
    monkeypatch.setenv("TURSO_DATABASE_URL", URL)
    monkeypatch.setenv("TURSO_AUTH_TOKEN", TOKEN)
    monkeypatch.setattr(db, "_turso_session", server)
    return server


def real_rows(n=3):
    return normalize([{"id": str(i), "title": "Data Analyst", "created": "2025-01-0%d" % (i % 9 + 1),
                       "salary_min": 70000 + i if i % 2 else None} for i in range(n)])


def test_settings_url_conversion_and_missing(monkeypatch):
    assert db.turso_settings() is None and not db.turso_configured()
    monkeypatch.setenv("TURSO_DATABASE_URL", URL)
    assert db.turso_settings() is None                      # token still missing
    monkeypatch.setenv("TURSO_AUTH_TOKEN", TOKEN)
    assert db.turso_settings() == ("https://test-db-myorg.turso.io", TOKEN)
    monkeypatch.setenv("TURSO_DATABASE_URL", "ftp://nope")
    with pytest.raises(db.TursoError, match="must start with libsql://"):
        db.turso_settings()


def test_roundtrip_through_turso(turso):
    assert db.upsert_postings(real_rows(5)) == 5
    df = db.load_postings()
    assert len(df) == 5 and df["is_demo"].dtype == bool and not df["is_demo"].any()
    assert df["salary_min"].isna().sum() == 3 and df.loc[df["id"] == "1", "salary_min"].iloc[0] == 70001
    url, body, headers = turso.requests[-1]
    assert url == "https://test-db-myorg.turso.io/v2/pipeline" and headers["Authorization"] == f"Bearer {TOKEN}"
    assert body["requests"][-1] == {"type": "close"}


def test_upsert_updates_in_place_and_large_loads_are_batched(turso):
    db.upsert_postings(real_rows(450))
    inserts = [r for r in turso.requests if r[1]["requests"][0]["stmt"]["sql"] == "BEGIN"]
    assert len(inserts) == 3                                        # 200 + 200 + 50
    for _, body, _ in inserts:
        assert body["requests"][-2]["stmt"]["sql"] == "COMMIT"
    db.upsert_postings(real_rows(450))                              # again: no duplicates
    assert len(db.load_postings()) == 450


def test_login_and_sql_and_network_errors_are_clear_and_leak_nothing(turso, monkeypatch):
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "wrong-token")
    with pytest.raises(db.TursoError, match="rejected the login") as err:
        db.load_postings()
    assert "wrong-token" not in str(err.value)

    monkeypatch.setenv("TURSO_AUTH_TOKEN", TOKEN)
    with pytest.raises(db.TursoError, match="SQL error"):
        with db.connect() as con:
            con.execute("SELECT * FROM no_such_table")

    class Down:
        def post(self, *a, **k):
            raise requests.ConnectionError("dns failure for test-db-myorg")
    monkeypatch.setattr(db, "_turso_session", Down())
    db._schema_ready.clear()
    with pytest.raises(db.TursoError, match="Could not reach Turso") as err:
        db.load_postings()
    assert "myorg" not in str(err.value) and TOKEN not in str(err.value)


def test_demo_and_real_rows_are_never_mixed(turso):
    demo = normalize([{"id": "d1", "title": "Data Analyst", "created": "2025-01-01", "is_demo": True}])
    with pytest.raises(ValueError, match="Refusing to write synthetic demo rows"):
        db.upsert_postings(demo)                                    # demo refused by default
    assert db.upsert_postings(demo, allow_demo=True) == 1           # explicit demo load is allowed
    with pytest.raises(ValueError, match="holds synthetic demo data"):
        db.upsert_postings(real_rows(2))                            # real refused while demo present
    assert db.clear_demo_rows() == 1 and db.load_postings().empty
    db.upsert_postings(real_rows(2))
    with pytest.raises(ValueError, match="holds real data"):
        db.upsert_postings(demo, allow_demo=True)                   # demo refused while real present
    assert db.clear_demo_rows() == 0 and len(db.load_postings()) == 2   # real rows untouched


def test_explicit_path_still_means_local_sqlite_even_with_turso_configured(turso, tmp_path):
    demo = normalize([{"id": "d1", "title": "Data Analyst", "created": "2025-01-01", "is_demo": True}])
    db.upsert_postings(demo, tmp_path / "demo.sqlite")
    assert turso.requests == [] and len(db.load_postings(tmp_path / "demo.sqlite")) == 1


def test_benchmark_tables_work_through_turso(turso, tmp_path):
    f = tmp_path / "MSA_M2024_dl.csv"
    pd.DataFrame({"AREA": ["36740"], "AREA_TITLE": ["Orlando-Kissimmee-Sanford, FL"], "OCC_CODE": ["15-1252"],
                  "OCC_TITLE": ["Software Developers"], "O_GROUP": ["detailed"], "TOT_EMP": ["11,000"],
                  "A_MEDIAN": ["110000"], "H_MEDIAN": ["52.9"]}).to_csv(f, index=False)
    load_oews(f)
    stored = db.load_table("oews_wages")
    assert stored.iloc[0]["employment"] == 11000 and stored.iloc[0]["reference_year"] == "2024"


def test_check_connection_reports_facts_only(turso):
    db.upsert_postings(real_rows(2))
    info = db.check_connection()
    assert info == {"backend": "Turso (hosted)", "reachable": True, "postings": 2, "demo_rows": 0}


def test_cli_turso_commands(turso, capsys):
    assert cli.main(["check-turso"]) == 0
    assert cli.main(["demo-turso"]) == 0 and cli.main(["check-turso"]) == 0
    out = capsys.readouterr().out
    assert "Loaded" in out and "synthetic demo rows" in out
    assert TOKEN not in out and "myorg" not in out                   # nothing sensitive is ever printed
    assert cli.main(["clear-demo"]) == 0 and db.load_postings().empty


def test_cli_turso_commands_without_settings_explain_what_to_do(capsys):
    assert cli.main(["check-turso"]) == 1 and "Turso is not configured" in capsys.readouterr().out
    assert cli.main(["demo-turso"]) == 1


def test_dashboard_reads_from_turso_and_hides_demo_rows(turso):
    from pathlib import Path

    import streamlit as st
    from streamlit.testing.v1 import AppTest
    st.cache_data.clear()
    assert cli.main(["demo-turso"]) == 0
    at = AppTest.from_file(str(Path(__file__).parents[1] / "app.py"), default_timeout=180).run()
    at.radio[0].set_value("My collected data").run()
    assert not at.exception
    assert not at.error                                              # no red banner: demo rows are hidden in this mode
    assert any("hidden" in c.value for c in at.sidebar.caption)      # a small note says demo rows are hidden
    assert len(at.tabs) == 4                                         # only the real BLS tabs and About remain
    st.cache_data.clear()

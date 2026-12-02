from pathlib import Path

from streamlit.testing.v1 import AppTest

from laboriq.cli import main
from laboriq.db import load_postings

APP = str(Path(__file__).parents[1] / "app.py")


def test_dashboard_runs_in_demo_mode_with_warning_and_no_credentials(monkeypatch):
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    at = AppTest.from_file(APP, default_timeout=180).run()
    assert not at.exception
    assert any("DEMO DATA" in e.value for e in at.error)
    assert len(at.tabs) == 10


def test_cli_demo_db_writes_separate_marked_database(tmp_path, capsys):
    out = tmp_path / "demo.sqlite"
    assert main(["demo-db", "--out", str(out)]) == 0
    df = load_postings(out)
    assert len(df) > 1000 and df["is_demo"].all()


def test_cli_ingest_without_credentials_fails_cleanly(monkeypatch, capsys):
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    monkeypatch.delenv("ADZUNA_APP_KEY", raising=False)
    assert main(["ingest-adzuna"]) == 1
    assert "Missing Adzuna credentials" in capsys.readouterr().out


def test_schedule_plist_has_daily_time_and_no_secrets():
    import plistlib
    from laboriq.scheduler import build_plist
    plist = plistlib.loads(build_plist(python="/x/python", hour=6, minute=15))
    assert plist["StartCalendarInterval"] == {"Hour": 6, "Minute": 15}
    assert plist["ProgramArguments"] == ["/x/python", "-m", "laboriq", "daily"]
    assert "KEY" not in str(plist).upper().replace("PYTHONPATH", "")  # no credentials embedded


def _no_sources(monkeypatch, tmp_path):
    from laboriq import greenhouse
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    monkeypatch.delenv("ADZUNA_APP_KEY", raising=False)
    monkeypatch.setattr(greenhouse, "GREENHOUSE_BOARDS_FILE", tmp_path / "none.txt")


def test_schedule_install_refuses_without_any_source(monkeypatch, tmp_path, capsys):
    _no_sources(monkeypatch, tmp_path)
    assert main(["schedule", "--install"]) == 1
    assert "Nothing to schedule" in capsys.readouterr().out


def test_schedule_rejects_bad_time(capsys):
    assert main(["schedule", "--hour", "25"]) == 1


def test_daily_without_any_source_fails_cleanly(monkeypatch, tmp_path, capsys):
    _no_sources(monkeypatch, tmp_path)
    assert main(["daily"]) == 1
    assert "No data source is configured" in capsys.readouterr().out

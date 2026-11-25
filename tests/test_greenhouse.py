import json

import pytest
import requests

from laboriq import cli, db, greenhouse, pipeline
from laboriq.greenhouse import (GreenhouseError, clean_html, collect_all, is_local, keep_first_seen,
                                read_board_tokens, to_record)


def job(jid, title, location="Orlando, FL", **extra):
    return {"id": jid, "title": title, "location": {"name": location}, "absolute_url": f"https://x/{jid}",
            "content": "&lt;p&gt;We use &lt;b&gt;Python&lt;/b&gt; and SQL&amp;nbsp;daily.&lt;/p&gt;", **extra}


class FakeResp:
    def __init__(self, payload=None, status=200):
        self.payload, self.status_code = payload, status

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError("boom")


class FakeSession:
    def __init__(self, boards):
        self.boards, self.urls = boards, []

    def get(self, url, params=None, headers=None, timeout=None):
        self.urls.append((url, params))
        token = url.split("/boards/")[1].split("/")[0]
        if token not in self.boards:
            return FakeResp(status=404)
        value = self.boards[token]
        return FakeResp(status=value) if isinstance(value, int) else FakeResp({"jobs": value})


BOARDS = {
    "acme": [job(1, "Senior Software Engineer"), job(2, "Account Executive"), job(3, "Data Analyst", "Austin, TX"),
             job(4, "Cloud Engineer", "Lake Mary, Florida", first_published="2025-03-10T12:00:00Z")],
}


def test_token_file_parsing_and_validation(tmp_path):
    f = tmp_path / "b.txt"
    f.write_text("# comment\nacme  # trailing comment\n\nbeta\nacme\n")
    assert read_board_tokens(f) == ["acme", "beta"]
    f.write_text("../../etc/passwd\n")
    with pytest.raises(GreenhouseError, match="not a valid board token"):
        read_board_tokens(f)
    assert read_board_tokens(tmp_path / "missing.txt") == []


def test_clean_html_handles_escaped_markup():
    assert clean_html("&lt;p&gt;Python &amp;amp; SQL&lt;/p&gt;") == "Python & SQL"
    assert clean_html(None) == ""


def test_location_filter():
    assert is_local("Orlando, FL") and is_local("Lake Mary, Florida") and is_local("Remote - Orlando")
    assert not is_local("Austin, TX") and not is_local("Remote") and not is_local(None)
    assert not is_local("Orlandoville")        # whole-word match only


def test_collect_filters_by_location_and_title_and_uses_safe_url(tmp_path):
    session = FakeSession(BOARDS)
    recs, stats = collect_all(["acme", "ghost"], session=session, pause=0, save_raw=False, db_path=tmp_path / "t.sqlite")
    assert [r["title"] for r in recs] == ["Senior Software Engineer", "Cloud Engineer"]
    assert stats["not_local"] == 1 and stats["not_tech_title"] == 1 and stats["boards_not_found"] == ["ghost"]
    assert session.urls[0][0] == "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
    assert session.urls[0][1] == {"content": "true"}


def test_record_dates_and_cleaning(tmp_path):
    recs, _ = collect_all(["acme"], session=FakeSession(BOARDS), pause=0, save_raw=False,
                          db_path=tmp_path / "t.sqlite", today="2025-06-02")
    by_title = {r["title"]: r for r in recs}
    assert by_title["Senior Software Engineer"]["created"] == "2025-06-02"   # no first_published -> first seen
    assert by_title["Cloud Engineer"]["created"] == "2025-03-10"
    assert by_title["Cloud Engineer"]["description"] == "We use Python and SQL daily."
    df = pipeline.normalize(recs, source="greenhouse")
    assert set(df["source"]) == {"greenhouse"} and set(df["occupation"]) == {"software_developer", "cloud_engineer"}


def test_first_seen_date_is_preserved_across_daily_runs(tmp_path):
    dbp = tmp_path / "t.sqlite"
    day1, _ = collect_all(["acme"], session=FakeSession(BOARDS), pause=0, save_raw=False, db_path=dbp, today="2025-06-02")
    db.upsert_postings(pipeline.normalize(day1, source="greenhouse"), dbp)
    day2, stats = collect_all(["acme"], session=FakeSession(BOARDS), pause=0, save_raw=False, db_path=dbp, today="2025-06-03")
    assert {r["title"]: r["created"] for r in day2}["Senior Software Engineer"] == "2025-06-02"
    assert stats["dates_kept_from_earlier_runs"] == 1
    db.upsert_postings(pipeline.normalize(day2, source="greenhouse"), dbp)
    assert len(db.load_postings(dbp)) == 2          # updated in place, not duplicated


def test_errors_are_clear_and_do_not_crash_silently():
    with pytest.raises(GreenhouseError, match="429"):
        collect_all(["acme"], session=FakeSession({"acme": 429}), pause=0, save_raw=False)
    with pytest.raises(GreenhouseError, match="request failed"):
        collect_all(["acme"], session=FakeSession({"acme": 500}), pause=0, save_raw=False)
    with pytest.raises(GreenhouseError, match="No board tokens"):
        collect_all([], pause=0)


def test_raw_archive_and_rebuild(tmp_path, monkeypatch):
    monkeypatch.setattr(greenhouse, "DATA", tmp_path)
    monkeypatch.setattr(pipeline, "DATA", tmp_path)
    collect_all(["acme"], session=FakeSession(BOARDS), pause=0, db_path=tmp_path / "t.sqlite", today="2025-06-02")
    files = list((tmp_path / "raw").glob("greenhouse_*.json"))
    assert len(files) == 1 and json.loads(files[0].read_text())["source"] == "greenhouse"
    assert pipeline.rebuild_from_raw(tmp_path / "r.sqlite") == 2


def test_cli_daily_runs_greenhouse_without_adzuna_and_reports_failure(monkeypatch, tmp_path, capsys):
    boards = tmp_path / "boards.txt"
    boards.write_text("acme\n")
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    monkeypatch.delenv("ADZUNA_APP_KEY", raising=False)
    monkeypatch.setattr(greenhouse, "GREENHOUSE_BOARDS_FILE", boards)
    monkeypatch.setattr(db, "DEFAULT_DB", tmp_path / "real.sqlite")
    monkeypatch.setattr(cli.db, "upsert_postings", lambda df, path=None: len(df))
    monkeypatch.setattr(cli.db, "log_run", lambda *a, **k: None)
    monkeypatch.setattr(greenhouse, "collect_all", lambda tokens=None, **k: ([], {"boards": 1, "jobs_seen": 0, "kept": 0, "boards_not_found": []}))
    assert cli.main(["daily"]) == 0 and "Greenhouse: 1 boards" in capsys.readouterr().out

    def boom(tokens=None, **k):
        raise GreenhouseError("down")
    monkeypatch.setattr(greenhouse, "collect_all", boom)
    assert cli.main(["daily"]) == 1 and "Greenhouse FAILED: down" in capsys.readouterr().out

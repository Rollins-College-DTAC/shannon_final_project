import pandas as pd
import pytest
import requests

from laboriq import ingest
from laboriq.benchmarks import load_oews, load_onet_skills
from laboriq.db import load_table
from laboriq.skills import extract_skills, skill_demand, skill_trends


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload, self.status_code = payload, status

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError("boom")


class FakeSession:
    def __init__(self, status=200):
        self.calls, self.status = [], status

    def get(self, url, params=None, timeout=None):
        self.calls.append(params)
        return FakeResponse({"results": [{"id": f"{params['what_phrase']}-{params['app_key'][:1]}", "title": "x"}]}, self.status)


def test_missing_credentials_raise_helpful_error(monkeypatch):
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    monkeypatch.delenv("ADZUNA_APP_KEY", raising=False)
    with pytest.raises(ingest.IngestionError, match="Missing Adzuna credentials"):
        ingest.get_credentials()


def test_collect_searches_each_occupation_and_tags_results(monkeypatch, tmp_path):
    monkeypatch.setattr(ingest, "DATA", tmp_path)
    session = FakeSession()
    recs = ingest.collect_all("id", "key", occupations=["data_analyst", "cloud_engineer"], pages=1, pause=0, session=session)
    assert [c["what_phrase"] for c in session.calls] == ["data analyst", "cloud engineer"]
    assert {r["search_occupation"] for r in recs} == {"data_analyst", "cloud_engineer"}
    assert len(list((tmp_path / "raw").glob("adzuna_*.json"))) == 1


def test_rate_limit_and_errors_never_leak_credentials():
    with pytest.raises(ingest.IngestionError, match="429"):
        ingest.fetch_query("data analyst", "id", "SECRETKEY", pages=1, pause=0, session=FakeSession(429))
    with pytest.raises(ingest.IngestionError) as err:
        ingest.fetch_query("data analyst", "id", "SECRETKEY", pages=1, pause=0, session=FakeSession(500))
    assert "SECRETKEY" not in str(err.value)


def test_oews_import_filters_orlando_and_handles_suppressed(tmp_path):
    csv = tmp_path / "MSA_M2024_dl.csv"
    pd.DataFrame({
        "AREA": ["36740", "36740", "12060", "36740"], "AREA_TITLE": ["Orlando-Kissimmee-Sanford, FL"] * 2 + ["Atlanta, GA", "Orlando-Kissimmee-Sanford, FL"],
        "OCC_CODE": ["15-1252", "15-1212", "15-1252", "15-0000"], "OCC_TITLE": ["Software Developers", "Info Sec Analysts", "Software Developers", "Computer"],
        "O_GROUP": ["detailed", "detailed", "detailed", "major"], "TOT_EMP": ["11,000", "1,200", "5", "50000"],
        "A_MEDIAN": ["110000", "#", "100000", "1"], "H_MEDIAN": ["52.9", "*", "48", "1"],
    }).to_csv(csv, index=False)
    db = tmp_path / "t.sqlite"
    out = load_oews(csv, db_path=db)
    assert len(out) == 2 and set(out["reference_year"]) == {"2024"}
    stored = load_table("oews_wages", db).set_index("soc_code")
    assert stored.loc["15-1252", "employment"] == 11000 and pd.isna(stored.loc["15-1212", "annual_median_wage"])


def test_oews_wrong_file_gives_clear_error(tmp_path):
    f = tmp_path / "x.csv"
    pd.DataFrame({"AREA": ["1"], "AREA_TITLE": ["Atlanta"], "OCC_CODE": ["a"], "OCC_TITLE": ["b"]}).to_csv(f, index=False)
    with pytest.raises(ValueError, match="No Orlando"):
        load_oews(f, db_path=tmp_path / "t.sqlite")
    with pytest.raises(ValueError, match="missing expected columns"):
        pd.DataFrame({"a": [1]}).to_csv(f, index=False); load_oews(f, db_path=tmp_path / "t.sqlite")


def test_onet_import_pivots_importance_and_level(tmp_path):
    f = tmp_path / "Skills.txt"
    pd.DataFrame({
        "O*NET-SOC Code": ["15-1252.00"] * 2 + ["15-1252.01"] * 2, "Title": ["Software Developers"] * 4,
        "Element Name": ["Programming", "Programming", "Programming", "Programming"],
        "Scale ID": ["IM", "LV", "IM", "LV"], "Data Value": ["4.0", "5.0", "3.0", "4.0"],
    }).to_csv(f, sep="\t", index=False)
    db = tmp_path / "t.sqlite"
    out = load_onet_skills(f, db_path=db)
    assert len(out) == 1 and out.iloc[0]["importance"] == 3.5 and out.iloc[0]["level"] == 4.5


def test_skill_extraction():
    got = extract_skills("Need Python, SQL and AWS. Experience with JavaScript and Power BI; not R or Java-only.")
    assert {"Python", "SQL", "AWS", "JavaScript", "Power BI"} <= set(got)
    assert "Java" not in extract_skills("Strong JavaScript skills")   # no false Java match
    assert extract_skills(None) == []


def test_skill_trends_detect_rising_skill_and_flag_small_samples(demo_df):
    t = skill_trends(demo_df[demo_df["occupation"] == "ai_ml_engineer"])
    assert not t.empty and t.set_index("skill").loc["LLMs", "change_points"] > 0
    tiny = skill_trends(demo_df.head(40), min_postings=30)
    assert tiny.empty or tiny["low_sample"].all()
    assert skill_demand(demo_df, "data_analyst")["skill"].iloc[0] in {"SQL", "Excel", "Tableau", "Power BI", "Python", "Statistics", "Data Visualization"}


def test_onet_import_keeps_only_project_soc_codes(tmp_path):
    f = tmp_path / "Skills.txt"
    rows = []
    for code in ["15-1252.00", "27-1011.00"]:          # software developer (kept) vs art director (dropped)
        for scale, val in [("IM", "4.0"), ("LV", "5.0")]:
            rows.append({"O*NET-SOC Code": code, "Title": "x", "Element Name": "Programming",
                         "Scale ID": scale, "Data Value": val})
    pd.DataFrame(rows).to_csv(f, sep="\t", index=False)
    out = load_onet_skills(f, db_path=tmp_path / "t.sqlite")
    assert list(out["soc_code"]) == ["15-1252"]

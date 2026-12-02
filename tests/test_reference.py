from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from laboriq import db
from laboriq.reference import OUTLOOK_COLUMNS, load_outlook, load_sectors

APP = str(Path(__file__).parents[1] / "app.py")


def test_sectors_file_is_complete_and_adds_up():
    s = load_sectors()
    total = s[s["is_total"]].iloc[0]
    parts = s[~s["is_total"]]
    assert len(parts) == 11 and total["sector"] == "Total Nonfarm"
    assert abs(parts["jobs_thousands"].sum() - total["jobs_thousands"]) < 0.2     # sectors add up to the total
    assert set(s["source_url"]) == {"https://www.bls.gov/eag/eag.fl_orlando_msa.htm"}
    assert (parts["jobs_thousands"] > 0).all()


def test_outlook_file_is_consistent():
    o = load_outlook()
    assert len(o) == 8 and list(o.columns) == OUTLOOK_COLUMNS
    implied = o["change_2025_35"] / o["jobs_2025"] * 100
    assert ((implied - o["pct_change_2025_35"]).abs() < 1.0).all()                 # growth % matches jobs change
    assert (o["annual_openings"] > 0).all() and (o["median_pay_2025"] > 50000).all()
    assert o["source_url"].str.startswith("https://www.bls.gov/ooh/").all()
    assert o.loc[o["pct_change_2025_35"].idxmin(), "occupation"] == "Network and computer systems administrators"
    pd.to_datetime(o["retrieved"])                                                   # dates are real dates


def test_outlook_projects_data_scientists_fastest():
    o = load_outlook().set_index("occupation")
    assert o["pct_change_2025_35"].idxmax() == "Data scientists"
    assert o["annual_openings"].idxmax().startswith("Software developers")


def test_clear_errors_for_missing_file_and_columns(tmp_path):
    with pytest.raises(ValueError, match="not found"):
        load_sectors(tmp_path / "nope.csv")
    bad = tmp_path / "bad.csv"
    pd.DataFrame({"sector": ["x"]}).to_csv(bad, index=False)
    with pytest.raises(ValueError, match="missing columns"):
        load_sectors(bad)
    with pytest.raises(ValueError, match="missing columns"):
        load_outlook(bad)


def test_dashboard_shows_real_bls_tabs_even_with_no_postings(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DEFAULT_DB", tmp_path / "empty.sqlite")                 # no database yet
    st.cache_data.clear()
    at = AppTest.from_file(APP, default_timeout=180).run()
    at.radio[0].set_value("My collected data").run()
    assert not at.exception
    assert len(at.tabs) == 5                                                          # Benchmarks, Sectors, Outlook, About
    assert any("No collected postings yet" in i.value for i in at.info)
    assert any("REAL DATA" in i.value for i in at.info)                               # sector/outlook banners render
    st.cache_data.clear()


def test_openings_file_is_complete_and_current():
    from laboriq.reference import load_openings, year_over_year
    op = load_openings()
    assert op["series_id"].nunique() == 4 and len(op) == 510
    for sid, g in op.groupby("series_id"):                                   # no missing months in any series
        months = pd.date_range(g["month"].min(), g["month"].max(), freq="MS")
        assert list(g["month"]) == list(months), sid
    assert (op["openings_thousands"] > 0).all()
    assert op["source_url"].str.startswith("https://data.bls.gov/timeseries/JTS").all()
    latest = op.sort_values("month").groupby("series_id").tail(1).set_index("geography", append=True)
    us = op[op["geography"] == "United States"]
    assert us["month"].max() == pd.Timestamp("2026-10-01") and us.loc[us["month"] == us["month"].max(), "preliminary"].all()
    fl = op[op["geography"] == "Florida"]
    assert fl["month"].max() == pd.Timestamp("2025-12-01") and not fl["preliminary"].any()


def test_openings_year_over_year_matches_the_published_values():
    from laboriq.reference import load_openings, year_over_year
    y = year_over_year(load_openings()).set_index("label")
    info, biz = y.loc["Information (U.S.)"], y.loc["Professional and business services (U.S.)"]
    assert (info["latest"], info["year_earlier"]) == (81, 117) and round(info["pct_change"]) == -31
    assert (biz["latest"], biz["year_earlier"]) == (1441, 1268) and round(biz["pct_change"]) == 14
    tot = y.loc["All industries (total nonfarm) (U.S.)"]
    assert (tot["latest"], tot["year_earlier"]) == (7739, 7170) and round(tot["pct_change"]) == 8
    fl = y.loc["All industries (total nonfarm) (Florida)"]
    assert (fl["latest"], fl["year_earlier"]) == (404, 443) and round(fl["pct_change"]) == -9

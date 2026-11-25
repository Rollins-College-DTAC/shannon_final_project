import pandas as pd
import pytest

from laboriq.db import load_postings, upsert_postings
from laboriq.pipeline import map_occupation, normalize


def test_occupation_mapping():
    assert map_occupation("Senior Software Engineer") == "software_developer"
    assert map_occupation("Machine Learning Engineer II") == "ai_ml_engineer"
    assert map_occupation("Mystery role") == "other"
    assert map_occupation(None) == "other"


def test_dedupe_clean_and_week_start():
    raw = [
        {"id": "1", "title": "Data Analyst", "created": "2024-01-03T10:00:00Z", "salary_min": -5},
        {"id": "1", "title": "Data Analyst", "created": "2024-01-03"},
        {"id": "2", "title": "  ", "created": "2024-01-03"},          # empty title dropped
        {"id": "3", "title": "Data Analyst", "created": "not a date"},  # bad date dropped
    ]
    df = normalize(raw)
    assert list(df["id"]) == ["1"]
    assert pd.isna(df.iloc[0]["salary_min"])
    assert df.iloc[0]["week_start"] == "2024-01-01"   # Wednesday -> that week's Monday


def test_adzuna_nested_fields_and_predicted_salary():
    df = normalize([{"id": "9", "title": "Cloud Engineer", "created": "2024-02-01",
                     "company": {"display_name": "Acme"}, "location": {"display_name": "Orlando, FL"},
                     "salary_is_predicted": "1", "salary_min": 90000}])
    assert df.iloc[0]["company"] == "Acme" and df.iloc[0]["salary_is_predicted"] == 1


def test_search_query_fallback_is_recorded():
    df = normalize([{"id": "5", "title": "Wizard of Data", "created": "2024-02-01", "search_occupation": "data_engineer"}])
    assert df.iloc[0]["occupation"] == "data_engineer" and df.iloc[0]["mapping_method"] == "search_query"


def test_empty_input_returns_expected_columns():
    assert normalize([]).empty


def test_database_roundtrip_and_demo_guard(tmp_path, demo_df):
    real = normalize([{"id": "1", "title": "Data Analyst", "created": "2024-01-03"}])
    db = tmp_path / "t.sqlite"
    assert upsert_postings(real, db) == 1
    assert upsert_postings(real, db) == 1                      # upsert, not duplicate
    assert len(load_postings(db)) == 1
    from laboriq import config
    with pytest.raises(ValueError):                            # demo rows refused in the real DB path
        upsert_postings(demo_df.head(3), config.DEFAULT_DB)

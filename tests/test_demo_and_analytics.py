import numpy as np
import pandas as pd

from laboriq.analytics import (data_quality_notes, descriptive_stats, detect_anomalies, salary_summary,
                               weekly_counts)
from laboriq.config import OCCUPATIONS


def test_demo_is_flagged_and_covers_ten_occupations(demo_df):
    assert demo_df["is_demo"].all() and (demo_df["source"] == "synthetic_demo").all()
    assert set(OCCUPATIONS) == set(demo_df["occupation"])
    assert demo_df["description"].str.contains("SYNTHETIC").all()


def test_weekly_counts_fills_gaps_and_drops_partial_week():
    df = pd.DataFrame({
        "occupation": ["data_analyst"] * 3, "week_start": ["2024-01-01", "2024-01-15", "2024-01-22"],
        "created": ["2024-01-02", "2024-01-16", "2024-01-23"],   # last week incomplete (only Tuesday seen)
    })
    w = weekly_counts(df)
    assert list(w["week"].dt.strftime("%Y-%m-%d")) == ["2024-01-01", "2024-01-08", "2024-01-15"]
    assert list(w["postings"]) == [1, 0, 1]                      # gap week is a real zero


def test_weekly_counts_empty():
    assert weekly_counts(pd.DataFrame(columns=["occupation", "week_start", "created"])).empty


def test_descriptive_stats_columns(demo_weekly):
    s = descriptive_stats(demo_weekly)
    assert len(s) == 10 and {"trend_per_week", "trend_p_value", "pct_change_4wk"} <= set(s.columns)
    assert (s["weeks"] == 104).all()


def test_salary_summary_excludes_predicted(demo_df):
    d = demo_df.head(50).copy()
    d["salary_min"], d["salary_max"], d["salary_is_predicted"] = 50000.0, 60000.0, 1
    assert salary_summary(d)["with_stated_salary"].sum() == 0


def test_anomaly_detector_finds_injected_spike_and_ignores_flat_series():
    weeks = pd.date_range("2024-01-01", periods=30, freq="W-MON")
    y = np.full(30, 20); y[22] = 90
    spiky = pd.DataFrame({"week": weeks, "occupation": "a", "postings": y})
    flat = pd.DataFrame({"week": weeks, "occupation": "b", "postings": np.full(30, 20)})
    out = detect_anomalies(pd.concat([spiky, flat]))
    assert out[(out.occupation == "a") & out.anomaly]["week"].tolist() == [weeks[22]]
    assert out[out.occupation == "a"].set_index("week").loc[weeks[22], "direction"] == "spike"
    assert not out[out.occupation == "b"]["anomaly"].any()
    assert out["anomaly"].dtype == bool


def test_no_look_ahead_in_anomaly_scores():
    weeks = pd.date_range("2024-01-01", periods=30, freq="W-MON")
    y = np.full(30, 20); y[25] = 90
    base = pd.DataFrame({"week": weeks, "occupation": "a", "postings": y})
    changed = base.copy(); changed.loc[28, "postings"] = 500        # change the FUTURE
    a, b = detect_anomalies(base), detect_anomalies(changed)
    assert a.loc[25, "robust_z"] == b.loc[25, "robust_z"]


def test_data_quality_notes_demo(demo_df, demo_weekly):
    assert any("Synthetic" in n for n in data_quality_notes(demo_df, demo_weekly))

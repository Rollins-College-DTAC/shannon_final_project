import numpy as np
import pandas as pd
import pytest

from laboriq.forecasting import MODELS, forecast_series, run_forecasts, walk_forward_errors


def _weekly(n, occ="a", level=20):
    rng = np.random.default_rng(0)
    return pd.DataFrame({"week": pd.date_range("2024-01-01", periods=n, freq="W-MON"), "occupation": occ,
                         "postings": (level + rng.normal(0, 2, n)).round().astype(int)})


@pytest.mark.parametrize("model", MODELS)
def test_each_model_returns_four_nonnegative_values(model):
    preds = forecast_series(list(range(10, 40)), model)
    assert len(preds) == 4 and min(preds) >= 0


def test_recursive_forecast_uses_own_predictions_not_last_value():
    y = [10 + 2 * i for i in range(30)]                  # clean upward line
    ridge = forecast_series(y, "ridge")
    assert ridge[3] > ridge[0] > y[-1] - 5               # keeps climbing instead of going flat
    assert len(set(forecast_series(y, "baseline_ma4"))) == 1


def test_walk_forward_never_uses_the_future():
    y = list(np.random.default_rng(1).integers(10, 30, 40))
    e1, _ = walk_forward_errors(y)
    y2 = y[:]; y2[-1] = 10_000                           # corrupt only the very last observation
    e2, _ = walk_forward_errors(y2)
    # Errors for early test origins are identical; only origins whose target window includes the last week change.
    assert e1["ridge"][:4] == e2["ridge"][:4]


def test_too_little_history_gives_no_forecast():
    m, f, s = run_forecasts(_weekly(10))
    assert f.empty and m.empty and s.iloc[0]["status"] == "insufficient_history"


def test_short_history_is_labeled_experimental():
    m, f, s = run_forecasts(_weekly(30))
    assert s.iloc[0]["status"] == "experimental"
    assert set(f["model"]) == set(MODELS) and f["week"].nunique() == 4
    assert (f["status"] == "experimental").all()


def test_long_history_status_and_selected_model_flagged():
    m, f, s = run_forecasts(_weekly(80))
    assert s.iloc[0]["status"] in {"validated_beats_baseline", "baseline_preferred"}
    assert f[f["selected"]]["model"].nunique() == 1
    assert {"mae", "rmse", "improvement_vs_baseline_pct"} <= set(m.columns)


def test_demo_forecasts_run_for_all_occupations(demo_weekly):
    m, f, s = run_forecasts(demo_weekly)
    assert len(s) == 10 and len(f) == 10 * 3 * 4

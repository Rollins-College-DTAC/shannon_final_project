"""Four-week-ahead forecasts of weekly job-posting counts.

Three models are compared for every occupation:
  * baseline_ma4  - repeat the average of the last 4 weeks (the bar the others must beat)
  * ridge         - Ridge regression on recent lags
  * random_forest - Random Forest regression on recent lags

Honesty rules built in:
  * Fewer than MIN_WEEKS_FOR_FORECAST weeks -> no forecast is produced.
  * Fewer than RELIABLE_HISTORY_WEEKS weeks -> every forecast is labeled "experimental".
  * Models are judged by walk-forward testing (always trained only on the past) and a
    machine-learning model is only "preferred" if it actually beats the baseline.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge

from .config import EVAL_ORIGINS, FORECAST_HORIZON_WEEKS, MIN_WEEKS_FOR_FORECAST, RELIABLE_HISTORY_WEEKS

MODELS = ["baseline_ma4", "ridge", "random_forest"]
N_LAGS = 4
MIN_IMPROVEMENT = 0.95   # a model must have MAE at least 5% lower than the baseline to be called validated


def _features(history) -> np.ndarray:
    """Features for predicting the NEXT week from the history so far: last 4 values + their mean."""
    last = np.asarray(history[-N_LAGS:], dtype=float)
    return np.concatenate([last[::-1], [last.mean()]]).reshape(1, -1)


def _training_set(y):
    X = np.vstack([_features(y[:i]) for i in range(N_LAGS, len(y))])
    return X, np.asarray(y[N_LAGS:], dtype=float)


def forecast_series(y, model_name, horizon=FORECAST_HORIZON_WEEKS):
    """Forecast `horizon` weeks ahead from history `y` with one model.

    Multi-step forecasts are recursive: each predicted week is appended to the history and
    used to predict the next one. Predictions are floored at zero.
    """
    y = list(map(float, y))
    if model_name == "baseline_ma4":
        return [float(np.mean(y[-N_LAGS:]))] * horizon
    X, target = _training_set(y)
    if model_name == "ridge":
        model = Ridge(alpha=1.0)
    elif model_name == "random_forest":
        model = RandomForestRegressor(n_estimators=60, min_samples_leaf=2, random_state=0, n_jobs=1)
    else:
        raise ValueError(f"Unknown model: {model_name}")
    model.fit(X, target)
    history, preds = y[:], []
    for _ in range(horizon):
        value = max(0.0, float(model.predict(_features(history))[0]))
        preds.append(value)
        history.append(value)
    return preds


def walk_forward_errors(y, horizon=FORECAST_HORIZON_WEEKS, origins=EVAL_ORIGINS):
    """Errors of each model on the most recent `origins` forecast start points.

    For each start point t the model sees only y[:t] and predicts y[t:t+horizon].
    Returns {model: [absolute errors...]} (all horizons pooled) and the number of start points.
    """
    n = len(y)
    first = max(MIN_WEEKS_FOR_FORECAST - horizon, n - horizon - origins + 1)
    starts = list(range(first, n - horizon + 1))
    errors = {m: [] for m in MODELS}
    for t in starts:
        actual = np.asarray(y[t:t + horizon], dtype=float)
        for m in MODELS:
            pred = np.asarray(forecast_series(y[:t], m, horizon))
            errors[m].extend((pred - actual).tolist())
    return errors, len(starts)


def _status(n_weeks, best_model, mae):
    if n_weeks < MIN_WEEKS_FOR_FORECAST:
        return "insufficient_history"
    if n_weeks < RELIABLE_HISTORY_WEEKS:
        return "experimental"
    if best_model != "baseline_ma4" and mae.get(best_model, np.inf) < MIN_IMPROVEMENT * mae["baseline_ma4"]:
        return "validated_beats_baseline"
    return "baseline_preferred"


STATUS_TEXT = {
    "insufficient_history": "Not enough weekly history to forecast.",
    "experimental": "Experimental: less than a year of weekly data. Treat as a demonstration, not a prediction.",
    "validated_beats_baseline": "A model beat the simple baseline by 5%+ in walk-forward testing on a year or more of data. Still an estimate, not a guarantee.",
    "baseline_preferred": "No model clearly beat the simple baseline; prefer the baseline.",
}


def run_forecasts(weekly: pd.DataFrame, horizon=FORECAST_HORIZON_WEEKS):
    """Evaluate and forecast every occupation.

    Returns (metrics, forecasts, summary):
      metrics   - per occupation/model: MAE, RMSE, and improvement vs the baseline
      forecasts - per occupation/model/future week: forecast value (+ approximate 80% band for the selected model)
      summary   - one row per occupation: selected model, status and note
    """
    metric_rows, forecast_rows, summary_rows = [], [], []
    for occ, g in weekly.groupby("occupation"):
        g = g.sort_values("week")
        y = g["postings"].to_numpy(dtype=float)
        n = len(y)
        if n < MIN_WEEKS_FOR_FORECAST:
            summary_rows.append({"occupation": occ, "weeks_of_history": n, "selected_model": None,
                                 "status": "insufficient_history", "note": STATUS_TEXT["insufficient_history"]})
            continue
        errors, n_origins = walk_forward_errors(y, horizon)
        mae = {m: float(np.mean(np.abs(e))) if e else np.nan for m, e in errors.items()}
        rmse = {m: float(np.sqrt(np.mean(np.square(e)))) if e else np.nan for m, e in errors.items()}
        valid = {m: v for m, v in mae.items() if not np.isnan(v)}
        best = min(valid, key=valid.get) if valid else "baseline_ma4"
        status = _status(n, best, mae)
        selected = "baseline_ma4" if status == "baseline_preferred" else best
        for m in MODELS:
            base = mae["baseline_ma4"]
            metric_rows.append({"occupation": occ, "model": m, "mae": mae[m], "rmse": rmse[m],
                                "improvement_vs_baseline_pct": (1 - mae[m] / base) * 100 if base and not np.isnan(mae[m]) else np.nan,
                                "test_origins": n_origins, "weeks_of_history": n})
        last_week = g["week"].max()
        for m in MODELS:
            preds = forecast_series(y, m, horizon)
            band = 1.28 * rmse[m] if m == selected and not np.isnan(rmse[m]) else np.nan
            for step, value in enumerate(preds, start=1):
                forecast_rows.append({"occupation": occ, "model": m, "week": last_week + pd.Timedelta(weeks=step),
                                      "forecast": value, "selected": m == selected,
                                      "lower": max(0.0, value - band) if band == band else np.nan,
                                      "upper": value + band if band == band else np.nan,
                                      "status": status})
        summary_rows.append({"occupation": occ, "weeks_of_history": n, "selected_model": selected,
                             "status": status, "note": STATUS_TEXT[status]})
    return pd.DataFrame(metric_rows), pd.DataFrame(forecast_rows), pd.DataFrame(summary_rows)

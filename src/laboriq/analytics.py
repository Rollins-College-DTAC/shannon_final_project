"""Descriptive statistics, salary summaries and anomaly detection on weekly posting counts."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import IsolationForest

from .config import ANOMALY_WINDOW_WEEKS, ANOMALY_Z_THRESHOLD, OCCUPATIONS


def weekly_counts(df: pd.DataFrame, drop_partial_last_week=True) -> pd.DataFrame:
    """Count postings per occupation per week (weeks start Monday), filling empty weeks with 0.

    Only the ten study occupations are kept ("other" is excluded). If the newest posting
    falls before the end of its week, that last week is incomplete and is dropped so it does
    not look like a collapse in demand.
    """
    empty = pd.DataFrame(columns=["week", "occupation", "postings"])
    if df.empty:
        return empty
    d = df[df["occupation"].isin(OCCUPATIONS)].copy()
    if d.empty:
        return empty
    d["week"] = pd.to_datetime(d["week_start"])
    last_week = d["week"].max()
    if drop_partial_last_week and pd.to_datetime(d["created"]).max() < last_week + pd.Timedelta(days=6):
        d = d[d["week"] < last_week]
        if d.empty:
            return empty
    weeks = pd.date_range(d["week"].min(), d["week"].max(), freq="W-MON")
    counts = d.groupby(["occupation", "week"]).size().unstack("occupation").reindex(weeks, fill_value=0).fillna(0)
    long = counts.rename_axis("week").reset_index().melt(id_vars="week", var_name="occupation", value_name="postings")
    long["postings"] = long["postings"].astype(int)
    return long.sort_values(["occupation", "week"]).reset_index(drop=True)


def descriptive_stats(weekly: pd.DataFrame) -> pd.DataFrame:
    """Per-occupation summary: level, variability, recent change and linear trend.

    `trend_per_week` is the slope of an ordinary least-squares line; `trend_p_value` tests
    whether that slope differs from zero. With few weeks or noisy counts it is weak evidence.
    """
    rows = []
    for occ, g in weekly.groupby("occupation"):
        y = g.sort_values("week")["postings"].to_numpy(dtype=float)
        n = len(y)
        recent, prior = (y[-4:].mean(), y[-8:-4].mean()) if n >= 8 else (np.nan, np.nan)
        slope = p_val = np.nan
        if n >= 6 and y.std() > 0:
            fit = stats.linregress(np.arange(n), y)
            slope, p_val = fit.slope, fit.pvalue
        rows.append({
            "occupation": occ, "weeks": n, "total_postings": int(y.sum()), "mean_weekly": y.mean(),
            "median_weekly": float(np.median(y)), "std_weekly": y.std(ddof=1) if n > 1 else np.nan,
            "last_4wk_mean": recent, "prior_4wk_mean": prior,
            "pct_change_4wk": (recent / prior - 1) * 100 if prior and prior > 0 else np.nan,
            "trend_per_week": slope, "trend_p_value": p_val,
        })
    return pd.DataFrame(rows).sort_values("total_postings", ascending=False).reset_index(drop=True)


def salary_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Posted-salary coverage and medians by occupation.

    Adzuna sometimes *estimates* salaries; those are excluded. `share_with_salary` shows how
    many postings state pay at all - when it is low, the medians describe a biased subset.
    """
    cols = ["occupation", "postings", "with_stated_salary", "share_with_salary", "median_min", "median_max"]
    d = df[df["occupation"].isin(OCCUPATIONS)]
    if d.empty:
        return pd.DataFrame(columns=cols)
    stated = d[(d["salary_is_predicted"].fillna(0) == 0) & d["salary_min"].notna()]
    out = d.groupby("occupation").size().rename("postings").to_frame()
    out["with_stated_salary"] = stated.groupby("occupation").size()
    out["median_min"] = stated.groupby("occupation")["salary_min"].median()
    out["median_max"] = stated.groupby("occupation")["salary_max"].median()
    out["with_stated_salary"] = out["with_stated_salary"].fillna(0).astype(int)
    out["share_with_salary"] = out["with_stated_salary"] / out["postings"]
    return out.reset_index()[cols]


def detect_anomalies(weekly: pd.DataFrame, window=ANOMALY_WINDOW_WEEKS, threshold=ANOMALY_Z_THRESHOLD) -> pd.DataFrame:
    """Flag unusual weeks.

    Method 1 (primary, `anomaly`): robust z-score. Each week is compared with the median and
    median-absolute-deviation of the PRECEDING `window` weeks only (no look-ahead).
    |z| >= threshold is flagged as a spike or drop. It needs at least 8 earlier weeks.

    Method 2 (exploratory, `iforest_outlier`): scikit-learn IsolationForest on each
    occupation's counts. It ignores time order, so it is shown only as a second opinion.

    A flag means "worth checking", not "something happened".
    """
    out = weekly.sort_values(["occupation", "week"]).copy()
    out["robust_z"] = np.nan
    out["anomaly"] = False
    out["direction"] = ""
    out["iforest_outlier"] = False
    for occ, idx in out.groupby("occupation").groups.items():
        y = out.loc[idx, "postings"].to_numpy(dtype=float)
        z = np.full(len(y), np.nan)
        for i in range(8, len(y)):
            past = y[max(0, i - window):i]
            med = np.median(past)
            mad = np.median(np.abs(past - med)) * 1.4826
            # Counts naturally vary by about sqrt(count) (Poisson noise). Using that as a floor stops
            # tiny MAD values from turning ordinary wobble into "anomalies".
            scale = max(mad, np.sqrt(max(med, 1.0)))
            z[i] = (y[i] - med) / scale
        out.loc[idx, "robust_z"] = z
        flagged = np.abs(np.nan_to_num(z)) >= threshold
        out.loc[idx, "anomaly"] = flagged
        out.loc[idx, "direction"] = np.where(flagged, np.where(z > 0, "spike", "drop"), "")
        if len(y) >= 12 and np.unique(y).size > 1:
            labels = IsolationForest(contamination="auto", random_state=42).fit_predict(y.reshape(-1, 1))
            out.loc[idx, "iforest_outlier"] = labels == -1
    return out.reset_index(drop=True)


def data_quality_notes(df: pd.DataFrame, weekly: pd.DataFrame) -> list:
    """Plain-language caveats about the loaded data, shown on the dashboard."""
    notes = []
    if df.empty:
        return ["No postings loaded."]
    if df["is_demo"].astype(bool).any():
        notes.append("Synthetic demo data: for software demonstration only.")
    if "retrieved_at" in df and df["retrieved_at"].nunique() == 1 and not df["is_demo"].astype(bool).any():
        notes.append("All postings came from a single collection run. Older weeks only include postings that were "
                     "still live at collection time, so early weeks are undercounted. Collect repeatedly over time.")
    weeks = weekly["week"].nunique() if not weekly.empty else 0
    notes.append(f"{weeks} weekly observations available.")
    other_share = (df["occupation"] == "other").mean()
    if other_share > 0.2:
        notes.append(f"{other_share:.0%} of postings did not match any of the ten occupations and are excluded from charts.")
    return notes

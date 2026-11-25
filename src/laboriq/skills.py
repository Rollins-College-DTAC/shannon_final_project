"""Skill extraction and skill-demand trends from posting descriptions."""
from __future__ import annotations

import re

import pandas as pd

from .config import SKILLS

_COMPILED = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in SKILLS.items()}


def extract_skills(text) -> list:
    """Return the skill names mentioned in a description (keyword matching)."""
    text = str(text or "")
    return [name for name, rx in _COMPILED.items() if rx.search(text)]


def posting_skills(df: pd.DataFrame) -> pd.DataFrame:
    """One row per (posting, skill). Adds no rows for postings without a description."""
    rows = []
    for rec in df[["id", "occupation", "week_start", "description"]].itertuples(index=False):
        for skill in extract_skills(rec.description):
            rows.append((rec.id, rec.occupation, rec.week_start, skill))
    return pd.DataFrame(rows, columns=["id", "occupation", "week_start", "skill"])


def skill_demand(df: pd.DataFrame, occupation=None, top=15) -> pd.DataFrame:
    """Share of postings mentioning each skill (optionally within one occupation)."""
    d = df if occupation in (None, "All") else df[df["occupation"] == occupation]
    if d.empty:
        return pd.DataFrame(columns=["skill", "postings", "share"])
    ps = posting_skills(d)
    counts = ps.groupby("skill")["id"].nunique().rename("postings").reset_index()
    counts["share"] = counts["postings"] / len(d)
    return counts.sort_values("postings", ascending=False).head(top).reset_index(drop=True)


def skill_trends(df: pd.DataFrame, window_days=90, min_postings=30) -> pd.DataFrame:
    """Compare each skill's share of postings in the latest window vs the window before it.

    `change_points` is the difference in share (percentage points). Rows are flagged
    `low_sample=True` when either window has fewer than `min_postings` postings, because
    small samples make share changes unreliable.
    """
    cols = ["skill", "recent_share", "prior_share", "change_points", "recent_postings", "prior_postings", "low_sample"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    dates = pd.to_datetime(df["created"])
    end = dates.max()
    recent_mask = dates > end - pd.Timedelta(days=window_days)
    prior_mask = (dates <= end - pd.Timedelta(days=window_days)) & (dates > end - pd.Timedelta(days=2 * window_days))
    n_recent, n_prior = int(recent_mask.sum()), int(prior_mask.sum())
    if n_prior == 0 or n_recent == 0:
        return pd.DataFrame(columns=cols)
    ps = posting_skills(df)
    rec_ids = set(df.loc[recent_mask, "id"])
    pri_ids = set(df.loc[prior_mask, "id"])
    rows = []
    for skill, ids in ps.groupby("skill")["id"]:
        ids = set(ids)
        r, p = len(ids & rec_ids) / n_recent, len(ids & pri_ids) / n_prior
        rows.append((skill, r, p, (r - p) * 100, n_recent, n_prior, n_recent < min_postings or n_prior < min_postings))
    out = pd.DataFrame(rows, columns=cols)
    return out.sort_values("change_points", ascending=False).reset_index(drop=True)

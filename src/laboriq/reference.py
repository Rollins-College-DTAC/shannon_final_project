"""Small reference tables from the U.S. Bureau of Labor Statistics (BLS).

These are REAL figures that were read from BLS pages and saved as CSV files in data/reference/,
each row with its source address and the date it was read. They are not collected automatically:
to refresh them, re-read the BLS page and edit the CSV (see data/README.md).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .config import DATA

REFERENCE_DIR = DATA / "reference"
SECTORS_CSV = REFERENCE_DIR / "bls_orlando_sectors.csv"
OUTLOOK_CSV = REFERENCE_DIR / "bls_outlook_2025_35.csv"
OPENINGS_CSV = REFERENCE_DIR / "bls_jolts_openings.csv"

SECTOR_COLUMNS = ["sector", "jobs_thousands", "pct_change_12m", "is_total", "note", "period", "source_url", "retrieved"]
OUTLOOK_COLUMNS = ["occupation", "project_groups", "jobs_2025", "pct_change_2025_35", "change_2025_35",
                   "annual_openings", "median_pay_2025", "outlook_label", "source_url", "retrieved"]


def _load(path, columns, numeric) -> pd.DataFrame:
    path = Path(path)
    if not path.exists():
        raise ValueError(f"Reference file not found: {path.name}. It should be in data/reference/.")
    df = pd.read_csv(path)
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise ValueError(f"{path.name} is missing columns: {missing}")
    for col in numeric:
        df[col] = pd.to_numeric(df[col], errors="raise")
    return df


def load_sectors(path=None) -> pd.DataFrame:
    """Orlando metro nonfarm employment by sector: jobs (thousands) and 12-month % change."""
    df = _load(path or SECTORS_CSV, SECTOR_COLUMNS, ["jobs_thousands", "pct_change_12m", "is_total"])
    df["is_total"] = df["is_total"].astype(bool)
    df["note"] = df["note"].fillna("")
    return df


def load_outlook(path=None) -> pd.DataFrame:
    """U.S. ten-year (2025-35) projections by occupation: growth, yearly openings and median pay."""
    df = _load(path or OUTLOOK_CSV, OUTLOOK_COLUMNS,
               ["jobs_2025", "pct_change_2025_35", "change_2025_35", "annual_openings", "median_pay_2025"])
    return df


OPENINGS_COLUMNS = ["series_id", "industry", "geography", "month", "openings_thousands", "preliminary", "source_url", "retrieved"]


def load_openings(path=None) -> pd.DataFrame:
    """Monthly job openings (thousands, seasonally adjusted) from BLS JOLTS, in long format (one row per series and month)."""
    df = _load(path or OPENINGS_CSV, OPENINGS_COLUMNS, ["openings_thousands", "preliminary"])
    df["month"] = pd.to_datetime(df["month"])
    df["preliminary"] = df["preliminary"].astype(bool)
    df["label"] = df["industry"] + " (" + df["geography"].replace({"United States": "U.S."}) + ")"
    return df.sort_values(["series_id", "month"]).reset_index(drop=True)


def year_over_year(openings: pd.DataFrame) -> pd.DataFrame:
    """For each series: its latest month, that value, the same month a year earlier, and the % change."""
    rows = []
    for sid, g in openings.groupby("series_id", sort=False):
        g = g.set_index("month")
        latest = g.index.max()
        before = latest - pd.DateOffset(years=1)
        if before not in g.index:
            continue
        now_v, then_v = float(g.loc[latest, "openings_thousands"]), float(g.loc[before, "openings_thousands"])
        rows.append({"series_id": sid, "label": g.loc[latest, "label"], "latest_month": latest, "latest": now_v,
                     "year_earlier_month": before, "year_earlier": then_v,
                     "pct_change": (now_v / then_v - 1) * 100, "preliminary": bool(g.loc[latest, "preliminary"])})
    return pd.DataFrame(rows)

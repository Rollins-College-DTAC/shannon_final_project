"""Import downloaded BLS OEWS and O*NET files into SQLite.

These are *reference* datasets you download yourself (see data/README.md). OEWS is an
annual cross-section, not a time series; O*NET describes occupations, not postings.
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from .config import OEWS_AREA_CODE, SOC_CROSSWALK
from .db import now_utc, replace_rows


def _read_table(path) -> pd.DataFrame:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(path, dtype=str)
    if suffix in {".txt", ".tsv"}:
        return pd.read_csv(path, sep="\t", dtype=str)
    return pd.read_csv(path, dtype=str)


def _to_number(series: pd.Series) -> pd.Series:
    """BLS uses '*', '**', '#' for suppressed or top-coded values; those become missing."""
    return pd.to_numeric(series.astype(str).str.replace(",", "", regex=False), errors="coerce")


def load_oews(path, db_path=None, reference_year=None) -> pd.DataFrame:
    """Read a BLS OEWS metropolitan-area file, keep Orlando rows, store them in SQLite.

    Expected columns: AREA, AREA_TITLE, OCC_CODE, OCC_TITLE, TOT_EMP, A_MEDIAN, H_MEDIAN.
    Rows are matched by area code 36740 or an area title containing "Orlando".
    """
    df = _read_table(path)
    df.columns = [c.strip().upper() for c in df.columns]
    missing = {"AREA", "OCC_CODE", "OCC_TITLE"} - set(df.columns)
    if missing:
        raise ValueError(f"OEWS file is missing expected columns: {sorted(missing)}")
    is_area = df["AREA"].astype(str).str.strip().eq(OEWS_AREA_CODE)
    if "AREA_TITLE" in df.columns:
        is_area |= df["AREA_TITLE"].astype(str).str.contains("Orlando", case=False, na=False)
    area = df[is_area].copy()
    if "O_GROUP" in area.columns:
        area = area[area["O_GROUP"].astype(str).str.lower().eq("detailed")]
    if area.empty:
        raise ValueError("No Orlando-Kissimmee-Sanford rows found. Check you downloaded the metropolitan "
                         "area file (MSA/BOS) rather than the national or state file.")
    if reference_year is None:
        match = re.search(r"(20\d\d)", Path(path).name)
        reference_year = match.group(1) if match else "unknown"
    out = pd.DataFrame({
        "soc_code": area["OCC_CODE"].astype(str).str.strip(),
        "occupation_title": area["OCC_TITLE"],
        "area_code": area["AREA"].astype(str).str.strip(),
        "area_title": area["AREA_TITLE"] if "AREA_TITLE" in area.columns else "",
        "employment": _to_number(area["TOT_EMP"]) if "TOT_EMP" in area.columns else float("nan"),
        "annual_median_wage": _to_number(area["A_MEDIAN"]) if "A_MEDIAN" in area.columns else float("nan"),
        "hourly_median_wage": _to_number(area["H_MEDIAN"]) if "H_MEDIAN" in area.columns else float("nan"),
        "reference_year": str(reference_year),
        "source_file": Path(path).name,
        "imported_at": now_utc(),
    })
    replace_rows("oews_wages", out, db_path)
    return out


def load_onet_skills(path, db_path=None) -> pd.DataFrame:
    """Read the O*NET 'Skills' file (Skills.txt or Skills.xlsx) and store importance/level per skill.

    Expected columns: O*NET-SOC Code, Title (optional), Element Name, Scale ID, Data Value.
    Scale IM = importance, LV = level. Detailed O*NET codes (15-1252.00) are averaged up to 6-digit SOC. Only the SOC codes in config.SOC_CROSSWALK are stored.
    """
    df = _read_table(path)
    required = {"O*NET-SOC Code", "Element Name", "Scale ID", "Data Value"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"O*NET skills file is missing expected columns: {sorted(missing)}")
    df = df[df["Scale ID"].isin(["IM", "LV"])].copy()
    df["soc_code"] = df["O*NET-SOC Code"].str[:7]
    df["value"] = pd.to_numeric(df["Data Value"], errors="coerce")
    title_col = "Title" if "Title" in df.columns else None
    wide = df.pivot_table(index=["soc_code", "Element Name"], columns="Scale ID", values="value", aggfunc="mean").reset_index()
    titles = (df.groupby("soc_code")[title_col].first() if title_col else pd.Series(dtype=str))
    out = pd.DataFrame({
        "soc_code": wide["soc_code"],
        "occupation_title": wide["soc_code"].map(titles).fillna(""),
        "skill": wide["Element Name"],
        "importance": wide.get("IM"),
        "level": wide.get("LV"),
        "source_file": Path(path).name,
        "imported_at": now_utc(),
    })
    # Keep only the SOC codes used by the project's ten occupations (keeps the database small and the import fast).
    wanted = {code for codes in SOC_CROSSWALK.values() for code in codes}
    out = out[out["soc_code"].isin(wanted)].reset_index(drop=True)
    replace_rows("onet_skills", out, db_path)
    return out

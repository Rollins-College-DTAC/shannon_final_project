"""Dashboard panels that show REAL reference data and need no job postings.

Used by app.py. They work in demo mode, with real collected data, and when the database has no postings yet.
"""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from .config import OCCUPATION_LABELS, SOC_CROSSWALK
from .db import TursoError, load_table
from .reference import load_outlook, load_sectors

PURPLE = "#7C4DCC"
GREY = "#8E86A3"
SHORT_NAMES = {"Software developers, quality assurance analysts, and testers": "Software developers & testers",
               "Computer and information research scientists": "Research scientists (AI/ML)",
               "Network and computer systems administrators": "Network & systems admins",
               "Database administrators and architects": "Database admins & architects",
               "Trade, Transportation, and Utilities": "Trade, transport & utilities"}


def _label(occ):
    return OCCUPATION_LABELS.get(occ, occ)


def render_benchmarks(chosen):
    """BLS OEWS wages and employment (Orlando) and the O*NET skills reference, from the database."""
    try:
        wages = load_table("oews_wages")
        onet = load_table("onet_skills")
    except TursoError as exc:
        st.warning(f"Benchmarks unavailable (could not read Turso): {exc}")
        wages, onet = pd.DataFrame(), pd.DataFrame()
    st.subheader("BLS OEWS wages and employment (Orlando metro)")
    if wages.empty:
        st.info("No OEWS data imported yet. Download the metro-area file from BLS and run "
                "`python -m laboriq import-oews <file>`. See data/README.md.")
    else:
        rows = []
        for occ in chosen:
            for soc in SOC_CROSSWALK[occ]:
                hit = wages[wages["soc_code"] == soc]
                for r in hit.itertuples():
                    rows.append({"occupation": _label(occ), "SOC": soc, "OEWS title": r.occupation_title,
                                 "employment": r.employment, "annual median wage": r.annual_median_wage,
                                 "reference year": r.reference_year})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption("The SOC crosswalk in config.py is an approximation; several groups share a SOC code and "
                   "OEWS is an annual survey, not comparable one-to-one with posting counts.")
    st.subheader("O*NET skills reference")
    if onet.empty:
        st.info("No O*NET data imported yet. Run `python -m laboriq import-onet <Skills file>`.")
    else:
        occ_o = st.selectbox("Occupation", chosen, format_func=_label, key="onet_occ")
        socs = SOC_CROSSWALK[occ_o]
        top = (onet[onet["soc_code"].isin(socs)].groupby("skill")[["importance", "level"]].mean()
               .sort_values("importance", ascending=False).head(10).reset_index())
        st.dataframe(top.round(2), hide_index=True, width="stretch")


def render_sectors():
    """Orlando job growth by sector (BLS Economy at a Glance), from data/reference/."""
    try:
        sectors = load_sectors()
    except ValueError as exc:
        st.warning(str(exc))
        return
    total = sectors[sectors["is_total"]].iloc[0]
    body = sectors[~sectors["is_total"]].copy()
    body["sector"] = body["sector"].replace(SHORT_NAMES)
    body["direction"] = body["pct_change_12m"].apply(lambda v: "Adding jobs" if v > 0 else "Losing jobs" if v < 0 else "No change")
    body["label"] = body["pct_change_12m"].apply(lambda v: f"{v:+.1f}%" if v else "0.0%")

    st.info("**REAL DATA** — U.S. Bureau of Labor Statistics, Orlando-Kissimmee-Sanford metro area, "
            f"{total['period']}.", icon="✅")
    c1, c2 = st.columns(2)
    c1.metric("Total nonfarm jobs", f"{total['jobs_thousands'] * 1000:,.0f}")
    c2.metric("Change over 12 months", f"{total['pct_change_12m']:+.1f}%")
    fig = px.bar(body.sort_values("pct_change_12m"), x="pct_change_12m", y="sector", orientation="h",
                 color="direction", text="label", title="12-month change in jobs by sector",
                 color_discrete_map={"Adding jobs": PURPLE, "Losing jobs": GREY, "No change": GREY})
    fig.update_layout(xaxis_title=None, yaxis_title=None, legend_title=None, height=520)
    fig.update_xaxes(ticksuffix="%")
    st.plotly_chart(fig)
    show = body[["sector", "jobs_thousands", "pct_change_12m", "note"]].rename(
        columns={"jobs_thousands": "jobs (thousands)", "pct_change_12m": "12-month change (%)"})
    st.dataframe(show.sort_values("12-month change (%)", ascending=False), hide_index=True, width="stretch")
    st.caption("This counts net jobs held, not job openings or hiring: a sector can hire heavily and still look flat if "
               "people leave as fast. Professional and Business Services includes computer systems design but also legal, "
               "accounting and staffing. The latest month is preliminary and may be revised. "
               f"Source: {body['source_url'].iloc[0]} (read {body['retrieved'].iloc[0]}).")


def render_outlook():
    """BLS ten-year projections by occupation (U.S.), from data/reference/."""
    try:
        out = load_outlook()
    except ValueError as exc:
        st.warning(str(exc))
        return
    out = out.copy()
    out["name"] = out["occupation"].replace(SHORT_NAMES)
    out["direction"] = out["pct_change_2025_35"].apply(lambda v: "Growing" if v > 0 else "Shrinking")
    out["growth_label"] = out["pct_change_2025_35"].apply(lambda v: f"{v:+.0f}%")
    out["openings_label"] = out["annual_openings"].apply(lambda v: f"{v:,.0f}")

    st.info("**REAL DATA** — U.S. Bureau of Labor Statistics projections for 2025 to 2035. These are national, "
            "not Orlando-specific.", icon="✅")
    left, right = st.columns(2)
    growth = px.bar(out.sort_values("pct_change_2025_35"), x="pct_change_2025_35", y="name", orientation="h",
                    color="direction", text="growth_label", title="Projected job growth, 2025 to 2035",
                    color_discrete_map={"Growing": PURPLE, "Shrinking": GREY})
    growth.update_layout(xaxis_title=None, yaxis_title=None, showlegend=False, height=480)
    growth.update_xaxes(ticksuffix="%")
    left.plotly_chart(growth)
    openings = px.bar(out.sort_values("annual_openings"), x="annual_openings", y="name", orientation="h",
                      text="openings_label", title="Average openings per year, 2025 to 2035",
                      color_discrete_sequence=[PURPLE])
    openings.update_layout(xaxis_title=None, yaxis_title=None, showlegend=False, height=480)
    right.plotly_chart(openings)
    show = out[["occupation", "project_groups", "jobs_2025", "pct_change_2025_35", "annual_openings",
                "median_pay_2025", "outlook_label"]].rename(columns={
        "project_groups": "LABORIQ group(s)", "jobs_2025": "U.S. jobs, 2025", "pct_change_2025_35": "growth 2025-35 (%)",
        "annual_openings": "openings per year", "median_pay_2025": "median pay, 2025", "outlook_label": "BLS outlook"})
    st.dataframe(show.sort_values("growth 2025-35 (%)", ascending=False), hide_index=True, width="stretch")
    st.caption("Openings include replacing people who retire or change careers, so an occupation can have openings even "
               "while its employment shrinks (as with network and systems administrators). Projections are estimates "
               "that rest on assumptions. Data analyst has no BLS page of its own; data scientists are its closest match. "
               f"Source: BLS Occupational Outlook Handbook (read {out['retrieved'].iloc[0]}); one page per occupation, "
               "linked in data/reference/bls_outlook_2025_35.csv.")


def render_about():
    st.markdown("""
**What this is.** A learning/analysis tool for advertised technology jobs in the Orlando-Kissimmee-Sanford area.

**What the numbers mean.** Counts are *postings collected from a job board*, not vacancies or hiring. Boards miss employers,
repeat listings, and change over time.

**Real vs demo.** The Benchmarks, Sectors and Outlook tabs show real U.S. Bureau of Labor Statistics data. The posting,
skill, anomaly and forecast tabs run on synthetic demo data until real postings are collected, and a banner says so.

**Forecast rules.** Fewer than 16 weeks → no forecast. Fewer than 52 weeks → always labeled *experimental*.
A machine-learning model is only called *validated* if it beats a simple moving-average baseline by 5%+ in walk-forward testing.

**Known limits.** Keyword matching misclassifies some titles and skills; salary fields are often missing; a single
collection run undercounts older weeks; BLS SOC codes do not map one-to-one to job titles.
""")

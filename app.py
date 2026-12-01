"""LABORIQ dashboard.  Run with:  streamlit run app.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))  # lets the app run without `pip install -e .`

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from laboriq.analytics import (data_quality_notes, descriptive_stats, detect_anomalies, salary_summary,
                               weekly_counts)
from laboriq.config import DEFAULT_DB, OCCUPATION_LABELS, REGION_NAME, SOC_CROSSWALK
from laboriq.db import TursoError, backend_name, load_postings, load_table, turso_configured
from laboriq.demo import demo_records
from laboriq.forecasting import STATUS_TEXT, run_forecasts
from laboriq.pipeline import normalize
from laboriq.skills import skill_demand, skill_trends

st.set_page_config(page_title="LABORIQ", page_icon="📊", layout="wide")


# ---- cached data loading (so the page stays fast when you change filters) ----------
@st.cache_data(show_spinner="Generating synthetic demo data...")
def get_demo():
    return normalize(demo_records(), source="synthetic_demo")


@st.cache_data(ttl=300, show_spinner="Reading database...")  # refreshes at least every 5 minutes
def get_real(backend, file_stamp):  # file_stamp makes the cache refresh when a local database file changes
    return load_postings()


@st.cache_data(show_spinner="Training forecasting models (walk-forward test)...")
def get_forecasts(weekly):
    return run_forecasts(weekly)


def label(occ):
    return OCCUPATION_LABELS.get(occ, occ)


# ---- sidebar ---------------------------------------------------------------------------
st.title("LABORIQ")
st.caption(f"Labor-market intelligence and forecasting · {REGION_NAME} · technology occupations")

with st.sidebar:
    st.header("Data")
    using_turso = turso_configured()
    mode = st.radio("Source", ["Demo data (synthetic)", "My collected data"], index=0,
                    help="Demo data is randomly generated in memory so the dashboard works without any keys.")
    st.caption(f"Stored data lives in: **{backend_name()}**. Credentials stay in your local .env file "
               "(or Streamlit's Secrets box when deployed).")

if mode.startswith("Demo"):
    df = get_demo()
    st.error("**DEMO DATA — SYNTHETIC.** Every number below is randomly generated for software demonstration. "
             "None of it describes the real Orlando job market.", icon="🚧")
else:
    try:
        stamp = 0 if using_turso else (DEFAULT_DB.stat().st_mtime if DEFAULT_DB.exists() else 0)
        df = get_real(backend_name(), stamp)
    except TursoError as exc:
        st.error(f"Could not read from Turso: {exc}")
        st.stop()
    if df.empty:
        st.info("No collected postings yet. Switch to demo data, or load some: `python -m laboriq demo-turso` "
                "(synthetic demo rows) or `python -m laboriq daily` (real data; see README).")
        st.stop()
    if df["is_demo"].astype(bool).any():
        st.error("**DEMO DATA — SYNTHETIC.** The database holds synthetic demo rows (loaded with `demo-turso`). "
                 "None of it describes the real Orlando job market.", icon="🚧")

occupations = sorted(o for o in df["occupation"].unique() if o in OCCUPATION_LABELS)
with st.sidebar:
    chosen = st.multiselect("Occupations", occupations, default=occupations, format_func=label)
if not chosen:
    st.warning("Select at least one occupation in the sidebar.")
    st.stop()

df_sel = df[df["occupation"].isin(chosen)]
weekly_all = weekly_counts(df)
weekly = weekly_all[weekly_all["occupation"].isin(chosen)]
if weekly.empty:
    st.warning("No weekly data for this selection.")
    st.stop()

tab_over, tab_trend, tab_skill, tab_anom, tab_fc, tab_bench, tab_about = st.tabs(
    ["Overview", "Trends", "Skills", "Anomalies", "4-week forecast", "Benchmarks (BLS / O*NET)", "About & limits"])

# ---- Overview --------------------------------------------------------------------------------
with tab_over:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Postings", f"{len(df_sel):,}")
    c2.metric("Weeks of data", weekly["week"].nunique())
    c3.metric("First posting", df_sel["created"].min())
    sal = salary_summary(df_sel)
    stated = int(sal["with_stated_salary"].sum()) if not sal.empty else 0
    c4.metric("Postings with stated pay", f"{stated / max(len(df_sel), 1):.0%}")
    totals = weekly.groupby("occupation")["postings"].sum().rename("postings").reset_index()
    totals["occupation"] = totals["occupation"].map(label)
    st.plotly_chart(px.bar(totals.sort_values("postings"), x="postings", y="occupation", orientation="h",
                           title="Total postings by occupation"))
    for note in data_quality_notes(df, weekly_all):
        st.caption("• " + note)

# ---- Trends --------------------------------------------------------------------------------
with tab_trend:
    plot = weekly.assign(occupation=weekly["occupation"].map(label))
    st.plotly_chart(px.line(plot, x="week", y="postings", color="occupation", title="Weekly postings"))
    stats_df = descriptive_stats(weekly)
    stats_df["occupation"] = stats_df["occupation"].map(label)
    st.subheader("Summary statistics")
    st.dataframe(stats_df.round(2), hide_index=True, width="stretch")
    st.caption("trend_per_week = least-squares slope in postings per week; trend_p_value tests whether the slope "
               "differs from zero. A small p-value is not proof of a lasting trend.")
    st.subheader("Stated salaries")
    sal = salary_summary(df_sel)
    sal["occupation"] = sal["occupation"].map(label)
    st.dataframe(sal.round(2), hide_index=True, width="stretch")
    st.caption("Estimated (predicted) salaries are excluded. Only postings that state pay are included, "
               "which may not represent all postings.")

# ---- Skills --------------------------------------------------------------------------------
with tab_skill:
    focus = st.selectbox("Occupation", ["All"] + chosen, format_func=lambda o: "All selected" if o == "All" else label(o))
    demand = skill_demand(df_sel, focus)
    if demand.empty:
        st.info("No skills detected in the descriptions.")
    else:
        st.plotly_chart(px.bar(demand.sort_values("share"), x="share", y="skill", orientation="h",
                               title="Share of postings mentioning each skill").update_xaxes(tickformat=".0%"))
    st.subheader("Skill share: latest 90 days vs the 90 days before")
    sub = df_sel if focus == "All" else df_sel[df_sel["occupation"] == focus]
    trends = skill_trends(sub)
    if trends.empty:
        st.info("Need at least 180 days of postings to compare skill trends.")
    else:
        st.dataframe(trends.round(3), hide_index=True, width="stretch")
        st.caption("change_points = change in share, in percentage points. Rows with low_sample=True rest on fewer "
                   "than 30 postings in a window and should be ignored. Descriptions from job boards are often truncated.")

# ---- Anomalies ------------------------------------------------------------------------------
with tab_anom:
    anomalies = detect_anomalies(weekly)
    flagged = anomalies[anomalies["anomaly"]]
    st.write(f"**{len(flagged)}** unusual weeks flagged (robust z-score ≥ 3.5 vs the previous 12 weeks).")
    occ_pick = st.selectbox("Occupation", chosen, format_func=label, key="anom_occ")
    one = anomalies[anomalies["occupation"] == occ_pick]
    fig = px.line(one, x="week", y="postings", title=f"{label(occ_pick)}: weekly postings with flagged weeks")
    hit = one[one["anomaly"]]
    fig.add_trace(go.Scatter(x=hit["week"], y=hit["postings"], mode="markers", name="flagged",
                             marker=dict(size=11, color="red")))
    st.plotly_chart(fig)
    if not flagged.empty:
        show = flagged[["week", "occupation", "postings", "direction", "robust_z"]].copy()
        show["occupation"] = show["occupation"].map(label)
        st.dataframe(show.round(2), hide_index=True, width="stretch")
    st.caption("A flag means 'worth checking', not 'something happened'. Possible causes include one employer "
               "posting in bulk, duplicate listings, holidays, or collection gaps. IsolationForest outliers are "
               "available in the data as a second, exploratory opinion.")

# ---- Forecast ------------------------------------------------------------------------------------
with tab_fc:
    metrics, forecasts, summary = get_forecasts(weekly_all)
    summary_sel = summary[summary["occupation"].isin(chosen)]
    if forecasts.empty:
        st.warning(STATUS_TEXT["insufficient_history"])
    else:
        occ_f = st.selectbox("Occupation", [o for o in chosen if o in set(forecasts["occupation"])],
                             format_func=label, key="fc_occ")
        row = summary[summary["occupation"] == occ_f].iloc[0]
        banner = st.warning if row["status"] in {"experimental", "baseline_preferred"} else st.info
        banner(f"**{row['status'].replace('_', ' ').title()}** — {row['note']}  "
               f"({row['weeks_of_history']} weeks of history; selected model: {row['selected_model']})")
        hist = weekly_all[weekly_all["occupation"] == occ_f].tail(26)
        fc = forecasts[(forecasts["occupation"] == occ_f) & forecasts["selected"]]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=hist["week"], y=hist["postings"], name="actual", mode="lines"))
        fig.add_trace(go.Scatter(x=fc["week"], y=fc["forecast"], name=f"forecast ({row['selected_model']})",
                                 mode="lines+markers", line=dict(dash="dash")))
        if fc["upper"].notna().all():
            fig.add_trace(go.Scatter(x=list(fc["week"]) + list(fc["week"])[::-1],
                                     y=list(fc["upper"]) + list(fc["lower"])[::-1], fill="toself",
                                     mode="lines", fillcolor="rgba(99,110,250,0.15)", line=dict(width=0),
                                     hoverinfo="skip", name="approx. 80% band"))
        fig.update_layout(title=f"{label(occ_f)}: next 4 weeks", yaxis_title="postings per week")
        st.plotly_chart(fig)
        st.subheader("How the models did on held-out weeks")
        m_one = metrics[metrics["occupation"] == occ_f].drop(columns=["occupation"]).round(2)
        st.dataframe(m_one, hide_index=True, width="stretch")
        st.caption("Walk-forward test: each model forecasts 4 weeks using only earlier data, repeated over the most "
                   "recent weeks. MAE/RMSE are in postings per week. 'improvement_vs_baseline_pct' > 0 means better "
                   "than repeating the last-4-week average. The shaded band is a rough ±1.28 RMSE range from past "
                   "errors, not a statistical guarantee.")
        with st.expander("Status for all selected occupations"):
            st.dataframe(summary_sel, hide_index=True, width="stretch")

# ---- Benchmarks --------------------------------------------------------------------------------------
with tab_bench:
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
                    rows.append({"occupation": label(occ), "SOC": soc, "OEWS title": r.occupation_title,
                                 "employment": r.employment, "annual median wage": r.annual_median_wage,
                                 "reference year": r.reference_year})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption("The SOC crosswalk in config.py is an approximation; several groups share a SOC code and "
                   "OEWS is an annual survey, not comparable one-to-one with posting counts.")
    st.subheader("O*NET skills reference")
    if onet.empty:
        st.info("No O*NET data imported yet. Run `python -m laboriq import-onet <Skills file>`.")
    else:
        occ_o = st.selectbox("Occupation", chosen, format_func=label, key="onet_occ")
        socs = SOC_CROSSWALK[occ_o]
        top = (onet[onet["soc_code"].isin(socs)].groupby("skill")[["importance", "level"]].mean()
               .sort_values("importance", ascending=False).head(10).reset_index())
        st.dataframe(top.round(2), hide_index=True, width="stretch")

# ---- About ----------------------------------------------------------------------------------------------
with tab_about:
    st.markdown("""
**What this is.** A learning/analysis tool for advertised technology jobs in the Orlando-Kissimmee-Sanford area.

**What the numbers mean.** Counts are *postings collected from a job board*, not vacancies or hiring. Boards miss employers,
repeat listings, and change over time.

**Forecast rules.** Fewer than 16 weeks → no forecast. Fewer than 52 weeks → always labeled *experimental*.
A machine-learning model is only called *validated* if it beats a simple moving-average baseline by 5%+ in walk-forward testing.

**Known limits.** Keyword matching misclassifies some titles and skills; salary fields are often missing; a single
collection run undercounts older weeks; BLS SOC codes do not map one-to-one to job titles.
""")

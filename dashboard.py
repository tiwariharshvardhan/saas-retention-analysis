"""SaaS Customer Retention & Regional Revenue Dashboard.

Queries the `orders` table in BigQuery live (loaded by pipeline.py) and renders:
  - Ask Gemini: any custom chart from a question in any language
  1. Cohort retention heatmap
  2. Implied churn rate trend
  3. Regional benchmarking
  4. Monthly revenue trend (MRR proxy)
  5. RFM segmentation

Run:
    streamlit run dashboard.py
"""

import os

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from google import genai
from google.cloud import bigquery

import ask

SQL_DIR = "sql"
DATASET = os.environ.get("BQ_DATASET", "saas_retention")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_LOCATION = os.environ.get("GEMINI_LOCATION", "global")

st.set_page_config(page_title="SaaS Retention & Revenue", layout="wide")


# --------------------------------------------------------------------------- #
# Data loading
# --------------------------------------------------------------------------- #
@st.cache_resource
def bq() -> bigquery.Client:
    return bigquery.Client()


@st.cache_resource
def gemini() -> genai.Client:
    return genai.Client(vertexai=True, project=bq().project, location=GEMINI_LOCATION)


@st.cache_resource
def rate_limits() -> tuple[ask.RateLimiter, ask.RateLimiter]:
    # shortcut: in-memory per Cloud Run instance, so keep max-instances low; move to Redis/Firestore if you scale out.
    return ask.RateLimiter(10, 3600), ask.RateLimiter(300, 86400)  # per visitor / hour, whole app / day


def dataset_id() -> str:
    return f"{bq().project}.{DATASET}"


def start_sql(name: str, params: list | None = None) -> bigquery.QueryJob:
    """Start a query without waiting, so independent queries run in parallel."""
    with open(os.path.join(SQL_DIR, name)) as f:
        query = f.read()
    job_config = bigquery.QueryJobConfig(default_dataset=dataset_id(), query_parameters=params or [])
    return bq().query(query, job_config=job_config)


def to_df(job: bigquery.QueryJob) -> pd.DataFrame:
    return job.to_dataframe(create_bqstorage_client=False)


@st.cache_data(ttl=600, show_spinner="Querying BigQuery…")
def load_data() -> tuple[dict[str, pd.DataFrame], int]:
    window_job = start_sql("00_churn_window.sql")
    jobs = {
        "cohort":   start_sql("01_cohort_retention.sql"),
        "regional": start_sql("03_regional_benchmarks.sql"),
        "revenue":  start_sql("04_revenue_trend.sql"),
    }
    window = to_df(window_job)
    churn_months = int(window["churn_months"].iloc[0]) if len(window) else 3  # nobody repurchased
    window_param = [bigquery.ScalarQueryParameter("churn_months", "INT64", churn_months)]
    jobs["churn"] = start_sql("02_churn_rate.sql", window_param)
    jobs["rfm"] = start_sql("05_rfm_segmentation.sql", window_param)
    return {k: to_df(job) for k, job in jobs.items()}, churn_months


# --------------------------------------------------------------------------- #
# App
# --------------------------------------------------------------------------- #
st.title("SaaS Customer Retention & Regional Revenue Analysis")
st.caption(
    "Cohort retention · Implied churn · Regional benchmarking · Revenue trend  |  "
    "Data: AWS SaaS Sales (Kaggle)"
)

try:
    data, churn_months = load_data()
except Exception as e:
    st.error(
        f"Couldn't query BigQuery: {e}\n\n"
        "Check your GCP credentials, and load the data first:\n\n"
        "```\npython pipeline.py\n```"
    )
    st.stop()

st.caption(
    f"**Churn definition:** a customer is inactive/churned if they place no order "
    f"within **{churn_months} months** of their last purchase "
    f"(= ceil(median repurchase interval × 2), derived from this dataset)."
)

# --------------------------------------------------------------------------- #
# Ask Gemini
# --------------------------------------------------------------------------- #
GEMINI_COLORS = "#4285f4, #9b72cb, #d96570"  # blue → purple → rose, Gemini's palette
st.markdown(f"""
<style>
.st-key-ask_gemini {{
  border: 1px solid rgba(155, 114, 203, .55);
  border-radius: 16px;
  padding: 1.25rem 1.5rem;
  background: linear-gradient(135deg, rgba(66,133,244,.12), rgba(155,114,203,.12), rgba(217,101,112,.08));
  box-shadow: 0 0 28px rgba(155, 114, 203, .25);
}}
.gemini-head {{ display: flex; align-items: center; gap: .9rem; flex-wrap: wrap; }}
.gemini-title {{
  font-size: 1.6rem; font-weight: 700; line-height: 1.2;
  background: linear-gradient(90deg, {GEMINI_COLORS});
  -webkit-background-clip: text; background-clip: text; color: transparent;
}}
.gemini-sub {{ opacity: .8; margin-top: .2rem; }}
.st-key-ask_gemini [data-testid="stBaseButton-primaryFormSubmit"] {{
  background: linear-gradient(90deg, {GEMINI_COLORS}); border: none; color: white;
}}
</style>
""", unsafe_allow_html=True)

with st.container(key="ask_gemini"):
    st.markdown(f"""
<div class="gemini-head">
  <svg width="44" height="44" viewBox="0 0 24 24" role="img" aria-label="Gemini">
    <defs><linearGradient id="gemini-g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#4285f4"/><stop offset=".55" stop-color="#9b72cb"/><stop offset="1" stop-color="#d96570"/>
    </linearGradient></defs>
    <path fill="url(#gemini-g)" d="M12 0C12 6.6 17.4 12 24 12C17.4 12 12 17.4 12 24C12 17.4 6.6 12 0 12C6.6 12 12 6.6 12 0Z"/>
  </svg>
  <div>
    <div class="gemini-title">Ask Gemini about this dashboard</div>
    <div class="gemini-sub">Ask your own specific question in any language. Gemini writes the query on the live data and draws the chart for you.</div>
  </div>
</div>
""", unsafe_allow_html=True)

    with st.form("ask_gemini_form", clear_on_submit=True, border=False):
        question = st.text_input(
            "Question", max_chars=300, label_visibility="collapsed",
            placeholder="e.g. Monthly revenue by segment in 2023 as a line chart  ·  Top 10 industries by profit",
        )
        submitted = st.form_submit_button("✨ Ask Gemini", type="primary")

    if submitted and question.strip():
        per_visitor, whole_app = rate_limits()
        visitor = st.context.headers.get("X-Forwarded-For", "local").split(",")[0].strip()
        if not (per_visitor.allow(visitor) and whole_app.allow("all")):
            st.warning("Too many questions right now — please try again later.")
        else:
            with st.spinner("Gemini is writing the query…"):
                try:
                    context = ask.table_context(bq(), f"{dataset_id()}.orders")
                    spec = ask.ask_gemini(gemini(), GEMINI_MODEL, question, context)
                    result = ask.run_readonly(bq(), spec.sql, dataset_id())
                    st.session_state.setdefault("answers", []).insert(0, (question, spec, result))
                except Exception as e:
                    st.error(f"Couldn't answer that: {e}")

    for asked, spec, result in st.session_state.get("answers", []):
        with st.container(border=True):
            st.markdown(f"**{asked}**")
            fig = ask.make_figure(spec, result)
            if fig is not None:
                st.plotly_chart(fig, width="stretch")
            else:
                st.dataframe(result, hide_index=True, width="stretch")
            with st.expander("Show SQL"):
                st.code(spec.sql, language="sql")

# --------------------------------------------------------------------------- #
# 1. Cohort retention heatmap
# --------------------------------------------------------------------------- #
st.subheader("Cohort Retention Heatmap")
st.caption("Each row = monthly cohort by first order. Cells = % of cohort still active at month N.")

cohort = data["cohort"]
pivot = cohort.pivot(index="cohort_month", columns="month_number", values="retention_pct")
pivot.columns = [f"M{int(c)}" for c in pivot.columns]

fig_cohort = go.Figure(
    go.Heatmap(
        z=pivot.values,
        x=pivot.columns.tolist(),
        y=pivot.index.tolist(),
        colorscale="RdYlGn",
        zmin=0,
        zmax=100,
        text=np.where(np.isnan(pivot.values), "", np.round(pivot.values, 1).astype(str) + "%"),
        texttemplate="%{text}",
        colorbar=dict(title="Retention %"),
    )
)
fig_cohort.update_layout(
    margin=dict(l=10, r=10, t=30, b=10),
    height=420,
    xaxis_title="Months since first order",
    yaxis_title="Cohort (first order month)",
)
st.plotly_chart(fig_cohort, width="stretch")

# Auto-insight: worst retention drop
m0 = cohort[cohort["month_number"] == 0].set_index("cohort_month")["retention_pct"]
# No M1 row means nobody came back, so it is 0%, not missing.
# shortcut: assumes every cohort's M1 is already in the past, true for this dataset (cohorts end 2020); revisit if new customers arrive.
m1 = cohort[cohort["month_number"] == 1].set_index("cohort_month")["retention_pct"].reindex(m0.index, fill_value=0)
drop = m0 - m1
if not drop.empty:
    worst = drop[drop == drop.max()].index  # ties: name every cohort with the same drop
    st.info(
        f"**Biggest M0→M1 drop:** cohort{'s' if len(worst) > 1 else ''} **{', '.join(worst)}** lost "
        f"**{drop.max():.1f}%** of customers after the first month — "
        "the highest early churn across all cohorts."
    )

# --------------------------------------------------------------------------- #
# 2. Implied churn rate trend
# --------------------------------------------------------------------------- #
st.subheader("Implied Churn Rate Over Time")
st.caption(f"Each month: % of customers acquired so far whose latest order is more than {churn_months} months old.")

churn = data["churn"]
fig_churn = px.line(
    churn, x="month", y="churn_rate_pct",
    markers=True,
    labels={"month": "Month", "churn_rate_pct": "Churn rate (%)"},
)
fig_churn.update_traces(line_color="#ef553b")
fig_churn.update_layout(margin=dict(l=10, r=10, t=30, b=10), height=340)
st.plotly_chart(fig_churn, width="stretch")

avg_churn = churn["churn_rate_pct"].mean()
peak_churn = churn.loc[churn["churn_rate_pct"].idxmax()]
st.info(
    f"**Average monthly churn:** {avg_churn:.1f}%.  "
    f"**Peak:** {peak_churn['churn_rate_pct']:.1f}% in {peak_churn['month']}."
)

# --------------------------------------------------------------------------- #
# 3. Regional benchmarking
# --------------------------------------------------------------------------- #
st.subheader("Regional Benchmarking")

reg = data["regional"]
col1, col2 = st.columns(2)

with col1:
    st.markdown("**Revenue by region**")
    fig_rev = px.bar(
        reg.sort_values("total_revenue", ascending=True),
        x="total_revenue", y="region", orientation="h",
        labels={"total_revenue": "Total Revenue ($)", "region": "Region"},
        color="total_revenue", color_continuous_scale="Blues",
    )
    fig_rev.update_layout(
        margin=dict(l=10, r=10, t=30, b=10),
        height=340,
        coloraxis_showscale=False,
    )
    st.plotly_chart(fig_rev, width="stretch")

with col2:
    st.markdown("**Net revenue retention by region** (last 12 months vs the 12 before)")
    fig_ret = px.bar(
        reg.sort_values("nrr_pct", ascending=True),
        x="nrr_pct", y="region", orientation="h",
        labels={"nrr_pct": "Net revenue retention (%)", "region": "Region"},
        color="nrr_pct", color_continuous_scale="RdYlGn",
    )
    fig_ret.update_layout(
        margin=dict(l=10, r=10, t=30, b=10),
        height=340,
        coloraxis_showscale=False,
    )
    st.plotly_chart(fig_ret, width="stretch")

st.markdown("**Full regional breakdown**")
disp = reg.copy()
disp["total_revenue"] = disp["total_revenue"].map("${:,.0f}".format)
disp["avg_order_value"] = disp["avg_order_value"].map("${:,.0f}".format)
disp["nrr_pct"] = disp["nrr_pct"].map("{:.1f}%".format)
disp.columns = ["Region", "Customers", "Net Revenue Retention",
                "Total Revenue", "Avg Order Value", "Total Orders"]
st.dataframe(disp, hide_index=True, width="stretch")

top_region = reg.loc[reg["total_revenue"].idxmax(), "region"]
low_nrr = reg.loc[reg["nrr_pct"].idxmin()]
st.info(
    f"**Top revenue region:** {top_region}.  "
    f"**Lowest net revenue retention:** {low_nrr['region']} ({low_nrr['nrr_pct']:.1f}%) — "
    "existing customers there grow their spend the least."
)

# --------------------------------------------------------------------------- #
# 4. Revenue trend (MRR proxy)
# --------------------------------------------------------------------------- #
st.subheader("Monthly Revenue Trend (MRR Proxy)")
st.caption("Aggregate monthly sales as a proxy for MRR. Growth % = month-over-month change.")

rev = data["revenue"]
fig_trend = go.Figure()
fig_trend.add_trace(go.Scatter(
    x=rev["month"], y=rev["revenue"],
    mode="lines+markers",
    line=dict(color="#00cc96"),
    name="Revenue",
))
fig_trend.update_layout(
    margin=dict(l=10, r=10, t=30, b=10),
    height=340,
    xaxis_title="Month",
    yaxis_title="Revenue ($)",
)
st.plotly_chart(fig_trend, width="stretch")

rev_disp = rev.copy()
rev_disp["revenue"] = rev_disp["revenue"].map("${:,.0f}".format)
rev_disp["mom_growth_pct"] = rev_disp["mom_growth_pct"].map(
    lambda v: f"{v:+.1f}%" if pd.notna(v) else "—"
)
rev_disp.columns = ["Month", "Revenue", "Active Customers", "Orders", "MoM Growth %"]
st.dataframe(rev_disp, hide_index=True, width="stretch")

best_month = rev.loc[rev["revenue"].idxmax()]
st.info(
    f"**Peak revenue month:** {best_month['month']} "
    f"(${best_month['revenue']:,.0f}, {best_month['active_customers']} active customers)."
)

# --------------------------------------------------------------------------- #
# 5. RFM segmentation
# --------------------------------------------------------------------------- #
st.subheader("Customer Segmentation (RFM)")
st.caption(
    f"Lost = no order for more than {churn_months} months. At Risk = missed the latest month. "
    "The rest are scored 1–5 on orders and revenue: Champions are top 40% on both, "
    "Loyal on one. Recency is measured from the latest order date in the dataset."
)

rfm = data["rfm"]

SEGMENT_ORDER = ["Champions", "Loyal", "Regular", "At Risk", "Lost"]
summary = (
    rfm.groupby("segment")
    .agg(
        customers=("customer_id", "count"),
        avg_recency_days=("recency_days", "mean"),
        avg_frequency=("frequency", "mean"),
        avg_monetary=("monetary", "mean"),
        total_revenue=("monetary", "sum"),
    )
    .reindex(SEGMENT_ORDER)
    .dropna(how="all")
    .reset_index()
)

col1, col2 = st.columns(2)
with col1:
    st.markdown("**Customers per segment**")
    fig_seg = px.bar(
        summary, x="segment", y="customers",
        color="segment",
        labels={"segment": "Segment", "customers": "Customers"},
    )
    fig_seg.update_layout(
        margin=dict(l=10, r=10, t=30, b=10), height=340, showlegend=False
    )
    st.plotly_chart(fig_seg, width="stretch")

with col2:
    st.markdown("**Revenue share per segment**")
    fig_pie = px.pie(
        summary, names="segment", values="total_revenue", hole=0.4,
    )
    fig_pie.update_layout(margin=dict(l=10, r=10, t=30, b=10), height=340)
    st.plotly_chart(fig_pie, width="stretch")

st.markdown("**Segment profile**")
seg_disp = summary.copy()
seg_disp["avg_recency_days"] = seg_disp["avg_recency_days"].map("{:.0f}".format)
seg_disp["avg_frequency"] = seg_disp["avg_frequency"].map("{:.1f}".format)
seg_disp["avg_monetary"] = seg_disp["avg_monetary"].map("${:,.0f}".format)
seg_disp["total_revenue"] = seg_disp["total_revenue"].map("${:,.0f}".format)
seg_disp.columns = ["Segment", "Customers", "Avg Recency (days)",
                    "Avg Orders", "Avg Monetary", "Total Revenue"]
st.dataframe(seg_disp, hide_index=True, width="stretch")

total_rev = rfm["monetary"].sum()
champ_rev = rfm.loc[rfm["segment"] == "Champions", "monetary"].sum()
at_risk_rev = rfm.loc[rfm["segment"] == "At Risk", "monetary"].sum()
champ_pct = (champ_rev / total_rev * 100) if total_rev else 0
st.info(
    f"**Champions drive {champ_pct:.1f}% of revenue.**  "
    f"**At Risk** customers hold **${at_risk_rev:,.0f}** in past revenue — "
    "the priority group for retention outreach before they slip to Lost."
)

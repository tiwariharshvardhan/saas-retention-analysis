# SaaS Customer Retention & Regional Revenue Analysis

An analyst-style dashboard that answers three core retention questions for a B2B SaaS sales business:

1. **Who retained?** — cohort heatmap showing monthly retention at M0–M6
2. **Who churned?** — implied churn rate trend over time
3. **Where?** — regional benchmarking by revenue, retention rate, and order value
4. **Which customers matter most?** — RFM segmentation into Champions, Loyal, At Risk, New, and Lost
5. **Anything else?** — ask Gemini in plain English and get a custom chart on the spot

Built with BigQuery + Gemini (Vertex AI) + Python + Streamlit, deployed on Cloud Run, using the [AWS SaaS Sales dataset](https://www.kaggle.com/datasets/nnthanh101/aws-saas-sales).

> **This is the `live-dashboard` branch:** the dashboard queries BigQuery live and adds Ask Gemini, deployed on Cloud Run. The original static version (precomputed CSVs, Streamlit Cloud) lives on [`main`](../../tree/main).

### Live Demo

**[saas-retention-149983535476.us-central1.run.app](https://saas-retention-149983535476.us-central1.run.app)** (Google Cloud Run)

---

## Dashboard

### Ask Gemini
Type a question like *“Monthly revenue by segment in 2023 as a line chart”*. Gemini writes one read-only BigQuery query and picks a chart type; the app runs the query and draws the chart. The SQL is shown under each answer.

### Cohort Retention Heatmap
![Cohort Retention](Screenshots/Cohort.png)

### Implied Churn Rate Over Time
![Churn Rate](Screenshots/Churn.png)

### Regional Benchmarking
![Regional Benchmarking](Screenshots/Regional.png)

### Monthly Revenue Trend
![Revenue Trend](Screenshots/Revenue.png)

### Customer Segmentation (RFM)
![RFM Segmentation](Screenshots/RFM.png)

---

## Churn Definition

> A customer is **inactive / churned** if they place no order within **N months** of their last purchase, where N = `ceil(median repurchase interval × 2)`.

N is derived from the data itself — not assumed — so the threshold reflects actual buying patterns rather than an arbitrary cutoff. It is computed live by `sql/00_churn_window.sql` and displayed on the dashboard.

---

## Project Structure

```
saas-retention-analysis/
├── data/
│   ├── SaaS-Sales.csv             # full Kaggle dataset (gitignored — add manually, see below)
│   └── SaaS-Sales-Sample-Data.csv # 49-row sample committed for reference
├── sql/
│   ├── 00_churn_window.sql        # churn window N from repurchase intervals
│   ├── 01_cohort_retention.sql    # monthly cohort × retention % heatmap data
│   ├── 02_churn_rate.sql          # monthly implied churn rate
│   ├── 03_regional_benchmarks.sql # revenue + retention by region
│   ├── 04_revenue_trend.sql       # MRR proxy + MoM growth
│   └── 05_rfm_segmentation.sql    # RFM scores + customer segments
├── pipeline.py                    # raw CSV → BigQuery table `saas_retention.orders`
├── dashboard.py                   # Streamlit app (queries BigQuery live)
├── ask.py                         # Ask Gemini: question → safe SQL → chart
├── test_ask.py                    # offline checks for ask.py
├── Dockerfile                     # Cloud Run image
└── requirements.txt
```

---

## Quick Start (local)

### 1. Get the data

Download the dataset from [Kaggle](https://www.kaggle.com/datasets/nnthanh101/aws-saas-sales) and place it at `data/SaaS-Sales.csv` (this file is gitignored; only a small sample, `data/SaaS-Sales-Sample-Data.csv`, is committed).

### 2. Install dependencies

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Point at your GCP project

Use a service-account key with **BigQuery Data Editor**, **BigQuery Job User** and **Vertex AI User**, in a project with the BigQuery and Vertex AI APIs enabled. Keep the key outside the repo.

```bash
export GOOGLE_APPLICATION_CREDENTIALS=/path/to/service-account.json
```

### 4. Load the data into BigQuery

```bash
python pipeline.py
```

This creates the dataset `saas_retention` (override with `BQ_DATASET`) and loads the CSV into the `orders` table, replacing what was there. To try it with the sample: `python pipeline.py --data data/SaaS-Sales-Sample-Data.csv`

### 5. Launch the dashboard

```bash
streamlit run dashboard.py
```

Charts query BigQuery live and are cached for 10 minutes, so re-running the pipeline with new data updates the dashboard.

---

## Deploy to Cloud Run

Needs the [gcloud CLI](https://cloud.google.com/sdk/docs/install) (`brew install --cask google-cloud-sdk`), logged in with `gcloud auth login`.

```bash
PROJECT=your-project-id
REGION=us-central1
gcloud config set project $PROJECT
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com bigquery.googleapis.com aiplatform.googleapis.com
```

The public app runs as its own **read-only** service account, so no key file is deployed:

```bash
gcloud iam service-accounts create retention-dashboard
SA=retention-dashboard@$PROJECT.iam.gserviceaccount.com
gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$SA --role=roles/bigquery.jobUser
gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$SA --role=roles/aiplatform.user
bq query --nouse_legacy_sql "GRANT \`roles/bigquery.dataViewer\` ON SCHEMA \`$PROJECT.saas_retention\` TO 'serviceAccount:$SA'"
```

```bash
gcloud run deploy saas-retention --source . --region $REGION \
  --service-account $SA --allow-unauthenticated --session-affinity \
  --max-instances 2 --memory 1Gi
```

`--session-affinity` keeps each visitor on one instance (Streamlit uses websockets). Optional env vars: `BQ_DATASET`, `GEMINI_MODEL` (default `gemini-3.8-flash`), `GEMINI_LOCATION` (default `global`).

### Guardrails on Ask Gemini

- Gemini only returns SQL + a chart spec; no generated code is executed.
- Each query is dry-run first and rejected unless it is a single `SELECT` reading only `orders`. It runs with a 100 MB bytes-billed cap and returns at most 5,000 rows.
- The app's service account can only read data.
- Rate limits: 10 questions per visitor per hour, 300 per day for the whole app (in memory, per instance).

---

## SQL Layer

Each `.sql` file in `sql/` is a standalone, readable BigQuery Standard SQL query — no ORM, no abstraction. They run against a single `orders` table that mirrors the raw CSV schema, with snake_case column names (`Order Date` → `order_date`).

| File | Output |
|---|---|
| `00_churn_window.sql` | Churn window N in months |
| `01_cohort_retention.sql` | Cohort month × month-number retention % |
| `02_churn_rate.sql` | Monthly churn rate (uses `@churn_months` parameter) |
| `03_regional_benchmarks.sql` | Revenue, repeat customers, retention % by region |
| `04_revenue_trend.sql` | Monthly revenue + MoM growth % |
| `05_rfm_segmentation.sql` | Recency, frequency, monetary scores + customer segment |

---

## Dashboard Sections

| Section | What it shows |
|---|---|
| **Ask Gemini** | Any custom chart from a plain-English question, with its SQL. |
| **Cohort Retention Heatmap** | Green = retained, red = churned. Steepest row = worst cohort. |
| **Implied Churn Rate** | Monthly churn % trend. Spike = retention event worth investigating. |
| **Regional Benchmarking** | Revenue rank + retention rank side by side. Divergence = opportunity. |
| **Revenue Trend** | MRR proxy with MoM growth %. Acceleration or deceleration visible at a glance. |
| **Customer Segmentation (RFM)** | Customers grouped into Champions, Loyal, At Risk, New, and Lost. |

---

## Tech Stack

- **BigQuery** — data warehouse; cohort, churn and RFM logic lives in `.sql` files
- **Gemini on Vertex AI** — turns questions into SQL + chart specs
- **Python / Pandas** — loading the data into BigQuery
- **Plotly** — heatmap, bar charts, line charts
- **Streamlit** — interactive dashboard
- **Cloud Run** — hosting

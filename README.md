# SaaS Customer Retention & Regional Revenue Analysis (Live)

A live analytics dashboard for a B2B SaaS sales business. It answers five questions:

1. **Who retained?** — cohort heatmap showing monthly retention at M0–M6
2. **Who churned?** — implied churn rate trend over time
3. **Where?** — regional benchmarking by revenue, retention rate, and order value
4. **Which customers matter most?** — RFM segmentation into Champions, Loyal, Regular, At Risk, and Lost
5. **Anything else?** — ask Gemini in any language and get a custom chart on the spot

Built with **BigQuery + Gemini (Vertex AI) + Streamlit**, running on **Google Cloud Run**, using the [AWS SaaS Sales dataset](https://www.kaggle.com/datasets/nnthanh101/aws-saas-sales).

> **This is the `live-dashboard` branch.** The original static version (precomputed CSVs, hosted on Streamlit Cloud) lives on [`main`](../../tree/main) and is unchanged.

### Live Demo

**[saas-retention-149983535476.us-central1.run.app](https://saas-retention-149983535476.us-central1.run.app)**

The first visit after a quiet period can take ~15 seconds while Cloud Run starts the app.

---

## What's different from the static version

| | Static version (`main`) | Live version (this branch) |
|---|---|---|
| Where the data lives | CSV files committed to the repo | A BigQuery table (`saas_retention.orders`) |
| How charts get their numbers | `pipeline.py` precomputes them once into `outputs/*.csv` | The dashboard queries BigQuery on every visit (cached 10 min) |
| New data | Re-run the pipeline, commit, push | Re-run `pipeline.py` — the dashboard picks it up |
| Custom questions | Not possible | **Ask Gemini** builds any chart from a question in any language |
| SQL dialect | SQLite | BigQuery Standard SQL |
| Churn window | Computed in Python | Computed in SQL (`sql/00_churn_window.sql`) |
| Hosting | Streamlit Community Cloud | Google Cloud Run |

---

## How it works

```
data/SaaS-Sales.csv ──pipeline.py──▶ BigQuery: saas_retention.orders
                                              │
                    ┌─────────────────────────┴──────────────────────────┐
                    ▼                                                    ▼
        sql/00–05 *.sql queries                           Ask Gemini (ask.py)
        → 5 fixed dashboard sections          question → Gemini → SQL + chart type
                                              → safety check → BigQuery → Plotly chart
                    └─────────────── dashboard.py (Streamlit on Cloud Run) ───────┘
```

1. **Load:** `pipeline.py` reads the Kaggle CSV, renames columns to snake_case (`Order Date` → `order_date`), and loads it into BigQuery.
2. **Dashboard:** `dashboard.py` runs the six SQL files in `sql/` against BigQuery (in parallel) and draws the charts with Plotly.
3. **Ask Gemini:** `ask.py` sends the question, the table schema and three sample rows to Gemini. Gemini returns one SQL query and a chart spec (type, x, y, color, title). The app checks the query, runs it, and draws the chart. The SQL is shown under each answer.

---

## Dashboard

### Ask Gemini
Type a question like *“Monthly revenue by segment in 2023 as a line chart”* or *“Top 10 industries by profit”*.
![Ask Gemini](Screenshots/AskGemini.png)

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

| Section | What it shows |
|---|---|
| **Ask Gemini** | Any custom chart from a question in any language, with its SQL. |
| **Cohort Retention Heatmap** | Green = retained, red = churned. Steepest row = worst cohort. |
| **Implied Churn Rate** | Monthly churn % trend. Spike = retention event worth investigating. |
| **Regional Benchmarking** | Revenue and net revenue retention (NRR) side by side. Low NRR = existing customers not growing. |
| **Revenue Trend** | MRR proxy with MoM growth %. Acceleration or deceleration visible at a glance. |
| **Customer Segmentation (RFM)** | Customers grouped into Champions, Loyal, Regular, At Risk, and Lost. |

---

## Churn Definition

> A customer is **inactive / churned** if they place no order within **N months** of their last purchase, where N = `ceil(median repurchase interval × 2)`.

N is derived from the data itself — not assumed — so the threshold reflects actual buying patterns rather than an arbitrary cutoff. It is computed live by `sql/00_churn_window.sql` (currently **2 months**) and shown on the dashboard.

---

## Ask Gemini guardrails

The link is public, so Gemini is boxed in:

- **No generated code runs.** Gemini only returns SQL text and a chart spec; the app draws the chart itself.
- **Read-only SQL.** Every query is dry-run first and rejected unless it is a single `SELECT` that reads only the `orders` table. `DELETE`, `DROP`, `CREATE`, multi-statement scripts and other tables are blocked.
- **Cost caps.** Each query may bill at most 100 MB (the whole table is ~2 MB) and returns at most 5,000 rows.
- **Read-only identity.** On Cloud Run the app runs as the `retention-dashboard` service account, which can only read the `saas_retention` dataset, run queries, and call Gemini. No key file is deployed.
- **Rate limits.** 10 questions per visitor per hour and 300 per day for the whole app (kept in memory on each instance).

---

## Project Structure

```
saas-retention-analysis/
├── data/
│   ├── SaaS-Sales.csv             # full Kaggle dataset (gitignored — add manually, see below)
│   └── SaaS-Sales-Sample-Data.csv # 49-row sample showing the CSV format
├── sql/
│   ├── 00_churn_window.sql        # churn window N from repurchase intervals
│   ├── 01_cohort_retention.sql    # monthly cohort × retention % heatmap data
│   ├── 02_churn_rate.sql          # monthly implied churn rate
│   ├── 03_regional_benchmarks.sql # revenue + net revenue retention by region
│   ├── 04_revenue_trend.sql       # MRR proxy + MoM growth
│   └── 05_rfm_segmentation.sql    # RFM scores + customer segments
├── Screenshots/                   # images used in this README
├── pipeline.py                    # raw CSV → BigQuery table `saas_retention.orders`
├── dashboard.py                   # Streamlit app (queries BigQuery live)
├── ask.py                         # Ask Gemini: question → safe SQL → chart
├── test_ask.py                    # offline checks for ask.py (no GCP needed)
├── Dockerfile                     # container image for Cloud Run
└── requirements.txt
```

### SQL layer

Each `.sql` file is a standalone, readable BigQuery Standard SQL query — no ORM, no abstraction. They run against the single `orders` table, which mirrors the raw CSV with snake_case column names.

| File | Output |
|---|---|
| `00_churn_window.sql` | Churn window N in months |
| `01_cohort_retention.sql` | Cohort month × month-number retention % |
| `02_churn_rate.sql` | Monthly churn rate among customers acquired so far (uses `@churn_months`) |
| `03_regional_benchmarks.sql` | Revenue, orders, avg order value and NRR by region |
| `04_revenue_trend.sql` | Monthly revenue + MoM growth % |
| `05_rfm_segmentation.sql` | Frequency and monetary scores + customer segment (uses `@churn_months`) |

---

## Run it locally

### 1. Get the data

Download the dataset from [Kaggle](https://www.kaggle.com/datasets/nnthanh101/aws-saas-sales) and place it at `data/SaaS-Sales.csv`. This file is gitignored; only the 49-row sample is committed.

### 2. Install dependencies

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Point at your GCP project

You need a project with the BigQuery and Vertex AI APIs enabled, and a service-account key with **BigQuery Data Editor**, **BigQuery Job User** and **Vertex AI User**. Keep the key outside the repo (`*.json` is gitignored as a safety net).

```bash
export GOOGLE_APPLICATION_CREDENTIALS=/path/to/service-account.json
```

### 4. Load the data into BigQuery

```bash
python pipeline.py
```

This creates the dataset `saas_retention` and loads the CSV into the `orders` table. It **replaces** whatever is in the table, so don't load the 49-row sample into a project whose dashboard is live.

### 5. Launch the dashboard

```bash
streamlit run dashboard.py
```

### 6. Run the offline checks

```bash
python test_ask.py
```

---

## Deploy to Cloud Run

Needs the [gcloud CLI](https://cloud.google.com/sdk/docs/install), logged in with `gcloud auth login`.

**One-time setup** — enable the APIs and create the read-only service account the app runs as:

```bash
PROJECT=your-project-id
gcloud config set project $PROJECT
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com bigquery.googleapis.com aiplatform.googleapis.com

gcloud iam service-accounts create retention-dashboard
SA=retention-dashboard@$PROJECT.iam.gserviceaccount.com
gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$SA --role=roles/bigquery.jobUser
gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$SA --role=roles/aiplatform.user
bq query --nouse_legacy_sql "GRANT \`roles/bigquery.dataViewer\` ON SCHEMA \`$PROJECT.saas_retention\` TO 'serviceAccount:$SA'"
```

**Deploy** — builds the `Dockerfile` with Cloud Build and starts the service:

```bash
gcloud run deploy saas-retention --source . --region us-central1 \
  --service-account $SA --allow-unauthenticated --session-affinity \
  --max-instances 2 --memory 1Gi
```

`--session-affinity` keeps each visitor on one instance (Streamlit uses websockets), and `--max-instances 2` keeps the in-memory rate limits meaningful and costs predictable.

**Updating** — pushing to GitHub does **not** redeploy. After changing the code, run this from the repo root on this branch:

```bash
gcloud run deploy saas-retention --source . --region us-central1
```

The full dataset and any `*.json` keys are never uploaded (they are gitignored, and gcloud skips gitignored files).

### Configuration

All optional, set with `--set-env-vars` on Cloud Run or `export` locally:

| Variable | Default | Used by |
|---|---|---|
| `BQ_DATASET` | `saas_retention` | pipeline + dashboard |
| `BQ_LOCATION` | `US` | pipeline (where the dataset is created) |
| `GEMINI_MODEL` | `gemini-3.8-flash` | dashboard |
| `GEMINI_LOCATION` | `global` | dashboard |

---

## Tech Stack

- **BigQuery** — data warehouse; cohort, churn and RFM logic lives in `.sql` files
- **Gemini on Vertex AI** — turns questions into SQL + chart specs
- **Streamlit** — the dashboard UI
- **Plotly** — heatmap, bar, line and pie charts
- **Pandas** — loading the CSV into BigQuery
- **Cloud Run + Cloud Build** — hosting and container builds

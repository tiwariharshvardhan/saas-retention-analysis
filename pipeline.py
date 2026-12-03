"""pipeline.py — load the raw Kaggle CSV into BigQuery.

Run once, and again whenever the data changes. The dashboard queries BigQuery
live, so there is nothing else to precompute.

Usage:
    export GOOGLE_APPLICATION_CREDENTIALS=/path/to/service-account.json
    python pipeline.py                        # loads data/SaaS-Sales.csv
    python pipeline.py --data path/to/file.csv
"""

import argparse
import os
import re

import pandas as pd
from google.cloud import bigquery

RAW_CSV = os.path.join("data", "SaaS-Sales.csv")
DATASET = os.environ.get("BQ_DATASET", "saas_retention")
BQ_LOCATION = os.environ.get("BQ_LOCATION", "US")


def load_raw(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, encoding="utf-8-sig")  # the Kaggle file starts with a BOM
    # BigQuery-friendly column names: "Order Date" -> order_date
    df.columns = [re.sub(r"\W+", "_", c.strip().lower()) for c in df.columns]
    df["order_date"] = pd.to_datetime(df["order_date"], format="%m/%d/%Y").dt.date
    return df


def main(raw_path: str) -> None:
    client = bigquery.Client()
    dataset = bigquery.Dataset(f"{client.project}.{DATASET}")
    dataset.location = BQ_LOCATION
    client.create_dataset(dataset, exists_ok=True)

    print(f"Loading {raw_path} ...")
    df = load_raw(raw_path)

    table = f"{client.project}.{DATASET}.orders"
    job_config = bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE")
    client.load_table_from_dataframe(df, table, job_config=job_config).result()
    print(f"  → {table}  ({len(df)} rows)")
    print("\nDone. Run: streamlit run dashboard.py")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default=RAW_CSV)
    args = parser.parse_args()
    main(args.data)

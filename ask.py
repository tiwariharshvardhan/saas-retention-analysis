"""Ask Gemini: plain-English question → read-only BigQuery SQL → Plotly chart.

Gemini only returns a SELECT query and a chart spec; it never runs code. The
query is dry-run first and rejected unless it is a single SELECT that reads
only the `orders` table, and it runs with a cap on bytes billed.
"""

import functools
import threading
import time
from collections import defaultdict, deque
from typing import Literal

import pandas as pd
import plotly.express as px
from google.cloud import bigquery
from google.genai import types
from pydantic import BaseModel

MAX_BYTES_BILLED = 100 * 1024**2  # 100 MB; the whole orders table is ~2 MB
MAX_ROWS = 5000
CHARTS = {"bar": px.bar, "line": px.line, "scatter": px.scatter, "area": px.area}

PROMPT = """You turn a business question into ONE BigQuery Standard SQL query and a chart.

Table `orders` (one row per order line of a B2B SaaS seller):
{schema}

Sample rows:
{sample}

Rules:
- Query only the table `orders`, with no project or dataset prefix.
- Write a single read-only SELECT (CTEs with WITH are fine). No DML, DDL or scripts.
- Aggregate so the result is small (at most a few hundred rows) and give every
  output column a clear snake_case alias.
- For months use FORMAT_DATE('%Y-%m', order_date) and sort by it.
- chart is one of: bar, line, scatter, area, pie, table. x and y must be output
  column aliases of your query (for pie: x = labels, y = values). color is an
  optional output column used to split series.
- If the question cannot be answered from this table, use chart "table" and say
  so in the title.

Question: {question}"""


class ChartSpec(BaseModel):
    sql: str
    chart: Literal["bar", "line", "scatter", "area", "pie", "table"]
    x: str | None = None
    y: str | None = None
    color: str | None = None
    title: str


@functools.cache
def table_context(client: bigquery.Client, table_id: str) -> tuple[str, str]:
    """Schema and a few sample rows, so Gemini knows the columns and their values."""
    table = client.get_table(table_id)
    schema = "\n".join(f"- {f.name} {f.field_type}" for f in table.schema)
    sample = client.list_rows(table, max_results=3).to_dataframe(create_bqstorage_client=False)
    return schema, sample.to_csv(index=False)


def ask_gemini(client, model: str, question: str, context: tuple[str, str]) -> ChartSpec:
    schema, sample = context
    response = client.models.generate_content(
        model=model,
        contents=PROMPT.format(schema=schema, sample=sample, question=question),
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ChartSpec,
            temperature=0,
        ),
    )
    if response.parsed is None:
        raise ValueError("Gemini didn't return a usable answer. Try rephrasing.")
    return response.parsed


def run_readonly(client: bigquery.Client, sql: str, dataset_id: str) -> pd.DataFrame:
    """Run Gemini's SQL only if it is a single SELECT over `orders`."""
    common = dict(default_dataset=dataset_id, maximum_bytes_billed=MAX_BYTES_BILLED)
    dry = client.query(sql, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False, **common))
    if dry.statement_type != "SELECT":
        raise ValueError(f"Only SELECT queries are allowed (got {dry.statement_type}).")
    allowed = f"{dataset_id}.orders"
    touched = {f"{t.project}.{t.dataset_id}.{t.table_id}" for t in dry.referenced_tables or []}
    if touched - {allowed}:
        raise ValueError("The query may only read the orders table.")
    rows = client.query(sql, job_config=bigquery.QueryJobConfig(**common)).result(max_results=MAX_ROWS)
    df = rows.to_dataframe(create_bqstorage_client=False)
    for col in df.columns:  # BigQuery DATE comes back as "dbdate"; plotly wants datetimes
        if str(df[col].dtype) == "dbdate":
            df[col] = pd.to_datetime(df[col])
    return df


def make_figure(spec: ChartSpec, df: pd.DataFrame):
    """Plotly figure for the spec, or None when the result should be shown as a table."""
    cols = set(df.columns)
    if spec.chart == "table" or df.empty or spec.x not in cols or spec.y not in cols:
        return None
    if spec.chart == "pie":
        return px.pie(df, names=spec.x, values=spec.y, title=spec.title)
    color = spec.color if spec.color in cols else None
    return CHARTS[spec.chart](df, x=spec.x, y=spec.y, color=color, title=spec.title)


class RateLimiter:
    """At most `limit` calls per `window` seconds per key."""

    def __init__(self, limit: int, window: float):
        self.limit, self.window = limit, window
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        with self.lock:
            hits = self.hits[key]
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True

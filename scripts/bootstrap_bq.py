"""
bootstrap_bq.py — create the BigQuery dataset and table for the triage agent.

Safe to run multiple times — skips creation if the dataset or table already exists.
Run this once before starting the agent for the first time.

Usage:
    python scripts/bootstrap_bq.py
"""

import os
import sys
from pathlib import Path


def load_env_file(path: Path) -> None:
    """Load KEY=VALUE pairs from a .env file into the environment."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> None:
    # Load .env so the script works without manually exporting env vars.
    repo_root = Path(__file__).resolve().parents[1]
    load_env_file(repo_root / "triage_agent" / ".env")

    project = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
    if not project:
        print("ERROR: GOOGLE_CLOUD_PROJECT is not set. Check triage_agent/.env.")
        sys.exit(1)

    from google.cloud import bigquery
    from google.cloud.exceptions import Conflict

    client = bigquery.Client(project=project)

    dataset_id = f"{project}.agent_demo"
    table_id = f"{project}.agent_demo.interaction_logs"

    # ------------------------------------------------------------------
    # Step 1: create dataset if it does not exist
    # ------------------------------------------------------------------
    dataset = bigquery.Dataset(dataset_id)
    dataset.location = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")

    try:
        client.create_dataset(dataset)
        print(f"Created dataset: {dataset_id}")
    except Conflict:
        print(f"Dataset already exists: {dataset_id}")

    # ------------------------------------------------------------------
    # Step 2: create table with schema if it does not exist
    # ------------------------------------------------------------------
    schema = [
        # When the interaction happened (UTC ISO-8601 string).
        bigquery.SchemaField("timestamp", "TIMESTAMP"),

        # Identifies all turns in one adk web session.
        bigquery.SchemaField("session_id", "STRING"),

        # The raw user message (capped at 500 chars).
        bigquery.SchemaField("user_query", "STRING"),

        # Comma-separated source filenames returned by search_docs.
        bigquery.SchemaField("retrieved_sources", "STRING"),

        # Triage outcome: "answer", "clarify", or "escalate".
        bigquery.SchemaField("decision", "STRING"),

        # First 300 chars of the agent reply.
        bigquery.SchemaField("response_preview", "STRING"),

        # True when the case was handed off to a human agent.
        bigquery.SchemaField("escalated", "BOOL"),
    ]

    table = bigquery.Table(table_id, schema=schema)

    try:
        client.create_table(table)
        print(f"Created table: {table_id}")
    except Conflict:
        print(f"Table already exists: {table_id}")

    print("\nBootstrap complete. You can now start the agent.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Bootstrap FAILED: {exc}")
        print("Checks: ADC login, BigQuery API enabled, project name in .env.")
        raise

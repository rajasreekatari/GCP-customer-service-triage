"""
bq_logger.py — BigQuery interaction logger for the triage agent.

Writes one row per conversation turn to BigQuery.
If BigQuery is unavailable (missing table, auth error, network issue),
the function logs a warning and returns gracefully — the agent never crashes.

Table: <GOOGLE_CLOUD_PROJECT>.agent_demo.interaction_logs
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime
from datetime import timezone

logger = logging.getLogger(__name__)

# Dataset and table names — must match what bootstrap_bq.py creates.
_DATASET = "agent_demo"
_TABLE = "interaction_logs"

# One session ID per process lifetime.
# All turns in a single `adk web` run share the same session ID.
_SESSION_ID = str(uuid.uuid4())


def log_interaction(
    user_query: str,
    decision: str,
    retrieved_sources: str,
    response_preview: str,
    escalated: bool,
) -> str:
    """
    Write one interaction row to BigQuery.

    Args:
        user_query:        The raw message the user sent.
        decision:          Triage outcome — "answer", "clarify", or "escalate".
        retrieved_sources: Comma-separated source filenames returned by search_docs,
                           or an empty string if no search was performed.
        response_preview:  First 300 characters of the agent's reply.
        escalated:         True if the case was escalated to a human agent.

    Returns:
        A short status string ("Interaction logged." or a warning message).
        The agent includes this in its internal trace but does not show it to the user.

    This function is registered as an ADK tool in agent.py.
    """
    project = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
    if not project:
        logger.warning("GOOGLE_CLOUD_PROJECT not set; skipping BigQuery log.")
        return "Logging skipped: GOOGLE_CLOUD_PROJECT not configured."

    # Build the row — all values are plain Python types (str, bool, int).
    row = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "session_id": _SESSION_ID,
        "user_query": (user_query or "")[:500],           # cap to avoid oversized rows
        "retrieved_sources": (retrieved_sources or "")[:500],
        "decision": (decision or "")[:50],
        "response_preview": (response_preview or "")[:300],
        "escalated": bool(escalated),
    }

    try:
        # Import here so a missing google-cloud-bigquery package fails loudly
        # only when logging is attempted, not at agent startup.
        from google.cloud import bigquery

        client = bigquery.Client(project=project)
        table_id = f"{project}.{_DATASET}.{_TABLE}"

        errors = client.insert_rows_json(table_id, [row])

        if errors:
            # insert_rows_json returns a list of error dicts; empty list means success.
            logger.warning("BigQuery insert returned errors: %s", errors)
            return f"Logging warning: {errors}"

        logger.info("Interaction logged to %s.", table_id)
        return "Interaction logged."

    except Exception as exc:
        # Never let a logging failure crash the agent.
        logger.warning(
            "BigQuery logging failed (%s: %s). Continuing without log.",
            type(exc).__name__,
            exc,
        )
        return f"Logging skipped: {type(exc).__name__}: {exc}"

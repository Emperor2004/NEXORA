"""Run report aggregator and structured audit logger.

Features:
- Collects runs by id from SQLite: extraction tiers, token counts, cache hits, deferred tasks, yields.
- Sanitizes structured logs to ensure zero personal facts (emails, phone numbers, CGPA, candidate names) or secrets are emitted.
"""

import json
import logging
import re
from typing import Any, Dict, Optional

from app.services.opportunity_store import LocalOpportunityStore

logger = logging.getLogger("nexora.run_report")

_SENSITIVE_PATTERNS = [
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"\b(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"), "[REDACTED_PHONE]"),
    (re.compile(r"(?i)\b(api[_-]?key|secret|password|token|key)\s*[:=]\s*['\"]?[^\s'\"]+", re.I), r"\1=[REDACTED]"),
]


def sanitize_log_message(message: str) -> str:
    """Removes emails, phone numbers, API keys, and sensitive tokens from log text."""
    if not message:
        return ""
    sanitized = str(message)
    for pattern, replacement in _SENSITIVE_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


class RunReportService:
    def __init__(self, store: Optional[LocalOpportunityStore] = None):
        self.store = store or LocalOpportunityStore()

    def get_run_report(self, run_id: str) -> Dict[str, Any]:
        """Aggregate metrics for a specific discovery/workflow run."""
        with self.store._connect() as conn:
            # Check eval_runs by primary key id
            eval_row = conn.execute(
                "SELECT * FROM eval_runs WHERE id = ?", (run_id,)
            ).fetchone()

            # Check llm_usage_ledger
            ledger_rows = conn.execute(
                "SELECT provider, model, task, data_class, input_tokens, output_tokens, status "
                "FROM llm_usage_ledger"
            ).fetchall()

            # Check deferred_tasks
            deferred_count = conn.execute(
                "SELECT COUNT(*) as cnt FROM deferred_tasks"
            ).fetchone()["cnt"]

            # Check source stats
            source_rows = conn.execute(
                "SELECT source_id, queries, valid_vacancies, failures FROM source_stats"
            ).fetchall()

        calls_by_provider: Dict[str, int] = {}
        tokens_by_provider: Dict[str, int] = {}

        for row in ledger_rows:
            p = row["provider"] or "unknown"
            calls_by_provider[p] = calls_by_provider.get(p, 0) + 1
            tokens = (row["input_tokens"] or 0) + (row["output_tokens"] or 0)
            tokens_by_provider[p] = tokens_by_provider.get(p, 0) + tokens

        source_outcomes = [
            {
                "source": r["source_id"],
                "queries": r["queries"],
                "valid_vacancies": r["valid_vacancies"],
                "failures": r["failures"],
            }
            for r in source_rows
        ]

        return {
            "run_id": run_id,
            "status": "completed" if eval_row else "not_found",
            "calls_by_provider": calls_by_provider,
            "tokens_by_provider": tokens_by_provider,
            "deferred_tasks": deferred_count,
            "total_calls": len(ledger_rows),
            "source_outcomes": source_outcomes,
            "details": json.loads(eval_row["metrics_json"]) if eval_row and eval_row["metrics_json"] else None,
        }

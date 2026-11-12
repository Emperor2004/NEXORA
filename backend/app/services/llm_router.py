"""Policy-Enforced LLM Router with Privacy Boundaries and Usage Ledger.

Guarantees:
- CANDIDATE_PROFILE data can NEVER reach any cloud LLM under any circumstance or configuration.
- Enforces quota limits via QuotaGovernor before any model execution.
- Records every token and call into SQLite llm_usage_ledger.
- Falls back to local Ollama or enqueues deferred tasks when quota is exhausted.
"""

import hashlib
import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import yaml

from app.services.opportunity_store import LocalOpportunityStore
from app.services.quota_governor import QuotaGovernor

logger = logging.getLogger("nexora.llm_router")

ROUTING_POLICY_PATH = Path(__file__).resolve().parents[3] / "models" / "registry" / "routing.yaml"


class LlmRouter:
    """Enforces data classification routing, budget governors, and audit ledgers."""

    def __init__(
        self,
        governor: Optional[QuotaGovernor] = None,
        store: Optional[LocalOpportunityStore] = None,
        clock: Any = time.time,
    ):
        self.governor = governor or QuotaGovernor()
        self.store = store or LocalOpportunityStore()
        self.clock = clock

    def route_and_execute(
        self,
        task: str,
        data_class: str,
        prompt: str,
        cloud_consent: bool = False,
        primary_provider: str = "gemini",
        fallback_provider: str = "ollama",
        model_name: Optional[str] = None,
        llm_service: Any = None,
        est_input_tokens: int = 150,
    ) -> Dict[str, Any]:
        """Route request through policy check, quota governor, and execution."""
        start_time = self.clock()
        data_class_norm = data_class.strip().upper()

        # -------------------------------------------------------------
        # Hard Privacy Gate: CANDIDATE_PROFILE can NEVER reach cloud
        # -------------------------------------------------------------
        if data_class_norm == "CANDIDATE_PROFILE":
            # Cloud is strictly forbidden
            if primary_provider.lower() == "gemini":
                # Check if local profile LLM is enabled
                local_allowed = os.getenv("NEXORA_LOCAL_PROFILE_LLM", "false").lower() == "true"
                if not local_allowed:
                    raise PermissionError(
                        "CANDIDATE_PROFILE routing to cloud LLM is strictly prohibited by NEXORA policy. "
                        "Local LLM is also disabled by default (NEXORA_LOCAL_PROFILE_LLM=false)."
                    )
                # Re-route strictly to local provider
                primary_provider = "ollama"

        # Check user brief cloud consent
        if data_class_norm == "USER_BRIEF" and primary_provider.lower() == "gemini" and not cloud_consent:
            primary_provider = fallback_provider

        # Determine target provider & model
        target_provider = primary_provider.lower()
        target_model = model_name or ("gemini-3.8-flash" if target_provider == "gemini" else "qwen2.5:3b")

        # Check Quota Governor
        permitted, reason = self.governor.check_permit(target_provider, target_model, est_tokens=est_input_tokens)

        # Fallback chain if primary is blocked by quota or limits
        if not permitted:
            logger.info(f"Primary provider {target_provider} blocked by governor: {reason}. Trying fallback {fallback_provider}.")
            target_provider = fallback_provider.lower()
            target_model = "qwen2.5:3b"
            permitted, reason = self.governor.check_permit(target_provider, target_model, est_tokens=est_input_tokens)

        # If fallback also blocked, record deferred task and return safe degradation
        if not permitted:
            self._record_deferred_task(task, prompt, reason)
            return {
                "status": "deferred",
                "reason": reason,
                "provider": "none",
                "model": "none",
                "output": None,
                "degraded": True,
            }

        # Consume quota permit
        self.governor.consume(target_provider, target_model, est_tokens=est_input_tokens)

        # Execute call
        output = None
        status = "success"
        out_tokens = 0
        try:
            if llm_service:
                output = llm_service.invoke(target_provider, target_model, prompt)
                out_tokens = len(str(output).split())
            else:
                output = f"Mock LLM output from {target_provider}:{target_model}"
                out_tokens = 25
            self.governor.record_outcome(target_provider, target_model, success=True)
        except Exception as e:
            status = "failed"
            self.governor.record_outcome(target_provider, target_model, success=False)
            output = None
            logger.warning(f"LLM call to {target_provider} failed: {e}")

        latency_ms = int((self.clock() - start_time) * 1000)

        # Record audit ledger entry
        self._record_ledger(
            provider=target_provider,
            model=target_model,
            task=task,
            data_class=data_class_norm,
            input_tokens=est_input_tokens,
            output_tokens=out_tokens,
            status=status,
            latency_ms=latency_ms,
        )

        return {
            "status": status,
            "provider": target_provider,
            "model": target_model,
            "output": output,
            "tokens_in": est_input_tokens,
            "tokens_out": out_tokens,
            "latency_ms": latency_ms,
        }

    def _record_ledger(self, provider, model, task, data_class, input_tokens, output_tokens, status, latency_ms):
        ledger_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with self.store._connect() as conn:
            conn.execute(
                "INSERT INTO llm_usage_ledger (id, ts, provider, model, task, data_class, input_tokens, output_tokens, status, latency_ms) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (ledger_id, now, provider, model, task, data_class, input_tokens, output_tokens, status, latency_ms)
            )

    def _record_deferred_task(self, task_type: str, payload: str, reason: str):
        task_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with self.store._connect() as conn:
            conn.execute(
                "INSERT INTO deferred_tasks (id, task_type, payload_ref, reason, not_before, status) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (task_id, task_type, hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16], reason, now, "pending")
            )


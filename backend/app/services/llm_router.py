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


class Permit:
    """Represents an acquired execution slot for an LLM call."""

    def __init__(
        self,
        router: "LlmRouter",
        provider: str,
        model: str,
        task: str,
        data_class: str,
        input_tokens: int,
        start_time: float,
    ):
        self.router = router
        self.provider = provider
        self.model = model
        self.task = task
        self.data_class = data_class
        self.input_tokens = input_tokens
        self.start_time = start_time
        self.completed = False

    def done(
        self,
        status: str = "success",
        error: Optional[Exception] = None,
        tokens_in: Optional[int] = None,
        tokens_out: Optional[int] = None,
    ) -> int:
        if self.completed:
            return int((self.router.clock() - self.start_time) * 1000)
        self.completed = True
        latency_ms = int((self.router.clock() - self.start_time) * 1000)
        actual_in = tokens_in if tokens_in is not None else self.input_tokens
        actual_out = tokens_out if tokens_out is not None else (0 if status != "success" else max(1, actual_in // 4))

        success = (status == "success")
        try:
            self.router.governor.record_outcome(self.provider, self.model, success=success)
        except Exception:
            pass

        self.router._record_ledger(
            provider=self.provider,
            model=self.model,
            task=self.task,
            data_class=self.data_class,
            input_tokens=actual_in,
            output_tokens=actual_out,
            status=status,
            latency_ms=latency_ms,
        )
        return latency_ms


class LlmRouter:
    """Enforces data classification routing, budget governors, and audit ledgers."""

    def __init__(
        self,
        governor: Optional[QuotaGovernor] = None,
        store: Optional[LocalOpportunityStore] = None,
        clock: Any = time.time,
    ):
        from app.services.quota_governor import get_process_governor
        self.store = store or LocalOpportunityStore()
        self.governor = governor or get_process_governor(store=self.store)
        self.clock = clock

    def acquire(
        self,
        task: str,
        data_class: str,
        provider: str,
        model: str,
        prompt: str,
        cloud_consent: bool = False,
        est_input_tokens: Optional[int] = None,
    ) -> Permit:
        """Acquire permission to call an LLM provider under quota and data policies."""
        from app.services.llm_policy import provider_allowed
        from app.services.llm_service import ProviderExecutionError

        data_class_norm = data_class.strip().upper()
        target_provider = provider.strip().lower()

        # Hard privacy check: CANDIDATE_PROFILE to cloud must fail closed
        if not provider_allowed(target_provider, data_class_norm, cloud_consent=cloud_consent):
            if data_class_norm == "CANDIDATE_PROFILE" and target_provider in {"gemini", "cloud"}:
                raise PermissionError(
                    "CANDIDATE_PROFILE routing to cloud LLM is strictly prohibited by NEXORA policy."
                )
            raise PermissionError(
                f"Provider '{target_provider}' is not authorized for data class '{data_class_norm}'"
            )

        est_tokens = est_input_tokens if est_input_tokens is not None else max(1, len(prompt.split()))

        # Check Quota Governor
        try:
            if hasattr(self.governor, "acquire_permit"):
                reservation = self.governor.acquire_permit(
                    target_provider, model, est_tokens=est_tokens
                )
                if isinstance(reservation, tuple) and len(reservation) == 2:
                    permitted, reason = reservation
                else:
                    # Some legacy test doubles expose dynamic attributes that
                    # return placeholders rather than implementing reservation.
                    permitted, reason = self.governor.check_permit(
                        target_provider, model, est_tokens=est_tokens
                    )
                    if permitted:
                        self.governor.consume(target_provider, model, est_tokens=est_tokens)
            else:
                # Compatibility for custom/legacy governors. The built-in
                # QuotaGovernor uses the atomic reservation path above.
                permitted, reason = self.governor.check_permit(
                    target_provider, model, est_tokens=est_tokens
                )
                if permitted:
                    self.governor.consume(target_provider, model, est_tokens=est_tokens)
        except Exception as exc:
            # Cloud fails closed on governor errors; local proceeds.
            if target_provider in {"gemini", "cloud"}:
                raise ProviderExecutionError(f"governor_error: {exc}") from exc
            permitted, reason = True, "local_governor_bypass"

        if not permitted:
            raise ProviderExecutionError("quota_denied")

        return Permit(
            router=self,
            provider=target_provider,
            model=model,
            task=task,
            data_class=data_class_norm,
            input_tokens=est_tokens,
            start_time=self.clock(),
        )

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
        """Legacy facade using acquire() and permit.done()."""
        from app.services.llm_service import ProviderExecutionError

        data_class_norm = data_class.strip().upper()
        target_provider = primary_provider.lower()
        target_model = model_name or ("gemini-3.8-flash" if target_provider == "gemini" else "qwen2.5:3b")

        # Candidate profile data is never eligible for a cloud route. Fail before
        # considering fallback so an explicit cloud request cannot be silently
        # reinterpreted as an allowed local operation.
        from app.services.llm_policy import provider_allowed
        if (data_class_norm == "CANDIDATE_PROFILE"
                and not provider_allowed(target_provider, data_class_norm, cloud_consent=cloud_consent)):
            raise PermissionError("CANDIDATE_PROFILE routing to cloud LLM is strictly prohibited by NEXORA policy.")

        try:
            permit = self.acquire(
                task=task,
                data_class=data_class_norm,
                provider=target_provider,
                model=target_model,
                prompt=prompt,
                cloud_consent=cloud_consent,
                est_input_tokens=est_input_tokens,
            )
        except (ProviderExecutionError, PermissionError) as primary_error:
            # A policy rejection (for example, USER_BRIEF without cloud consent)
            # should route to the configured local fallback. The policy gate is
            # applied again to the fallback, so prohibited data still fails closed.
            if isinstance(primary_error, PermissionError) or "quota_denied" in str(primary_error):
                target_provider = fallback_provider.lower()
                target_model = "qwen2.5:3b"
                try:
                    permit = self.acquire(
                        task=task,
                        data_class=data_class_norm,
                        provider=target_provider,
                        model=target_model,
                        prompt=prompt,
                        cloud_consent=cloud_consent,
                        est_input_tokens=est_input_tokens,
                    )
                except (ProviderExecutionError, PermissionError) as fallback_error:
                    if isinstance(primary_error, PermissionError):
                        raise primary_error from fallback_error
                    self._record_deferred_task(task, prompt, "quota_denied")
                    return {
                        "status": "deferred",
                        "reason": str(fallback_error) or "quota_denied",
                        "provider": "none",
                        "model": "none",
                        "output": None,
                        "degraded": True,
                    }
            else:
                raise primary_error

        output = None
        status = "success"
        out_tokens = 25
        try:
            if llm_service:
                output = llm_service.invoke(target_provider, target_model, prompt)
                out_tokens = len(str(output).split())
            else:
                output = f"Execution output from {target_provider}:{target_model}"
            latency_ms = permit.done(status="success", tokens_out=out_tokens)
        except Exception as e:
            latency_ms = permit.done(status="failed", error=e)
            status = "failed"
            output = None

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


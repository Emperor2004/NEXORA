"""Task-local, privacy-safe model execution trace."""

from contextvars import ContextVar
import hashlib


_model_trace: ContextVar[dict | None] = ContextVar("nexora_model_trace", default=None)


def start_model_trace(
    *, task_name: str | None = None,
    privacy_classification: str = "public",
    allow_cloud_processing: bool = False,
):
    return _model_trace.set({
        "provider": None,
        "model": None,
        "prompt_hash": None,
        "task_name": task_name,
        "privacy_classification": privacy_classification,
        "allow_cloud_processing": allow_cloud_processing,
        "provider_attempts": [],
        "fallback_reason": None,
        "resource_failures": [],
    })


def record_model_call(provider: str, model: str):
    trace = _model_trace.get()
    if trace is not None:
        trace["provider"] = provider
        trace["model"] = model


def record_provider_attempt(
    provider: str,
    model: str,
    *,
    duration_seconds: float,
    outcome: str,
    failure_reason: str | None = None,
    resource_failure: str | None = None,
):
    trace = _model_trace.get()
    if trace is None:
        return
    trace["provider_attempts"].append({
        "provider": provider,
        "model": model,
        "duration_seconds": round(duration_seconds, 3),
        "outcome": outcome,
        "failure_reason": failure_reason,
        "resource_failure": resource_failure,
    })
    if outcome == "succeeded":
        trace["provider"] = provider
        trace["model"] = model
    elif resource_failure:
        trace["resource_failures"].append(resource_failure)


def record_fallback_reason(reason: str):
    trace = _model_trace.get()
    if trace is not None and trace.get("fallback_reason") is None:
        trace["fallback_reason"] = reason


def record_prompt(system_prompt: str):
    trace = _model_trace.get()
    if trace is not None:
        trace["prompt_hash"] = hashlib.sha256(
            system_prompt.encode("utf-8")
        ).hexdigest()


def get_model_trace() -> dict:
    trace = _model_trace.get() or {}
    return {
        **trace,
        "provider_attempts": [dict(item) for item in trace.get("provider_attempts", [])],
        "resource_failures": list(trace.get("resource_failures", [])),
    }


def reset_model_trace(token):
    _model_trace.reset(token)

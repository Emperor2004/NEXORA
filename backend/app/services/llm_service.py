"""Structured LLM routing with lazy, serialized local inference."""

from contextlib import contextmanager
from contextvars import ContextVar
import importlib
import json
import logging
import os
import threading
import time
from pathlib import Path

from dotenv import load_dotenv

from app.services.llm_policy import canonical_data_class, provider_allowed
from app.services.model_trace import (
    get_model_trace,
    record_fallback_reason,
    record_model_call,
    record_prompt,
    record_provider_attempt,
)

ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(ENV_PATH)

logger = logging.getLogger("nexora.llm")

_REAL_USAGE: ContextVar[dict | None] = ContextVar("real_usage", default=None)
_PROCESS_ROUTER = None


def get_process_router():
    global _PROCESS_ROUTER
    if _PROCESS_ROUTER is None:
        from app.services.llm_router import LlmRouter
        _PROCESS_ROUTER = LlmRouter()
    return _PROCESS_ROUTER


def set_process_router(router) -> None:
    global _PROCESS_ROUTER
    _PROCESS_ROUTER = router

OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
PRIMARY_PROVIDER = os.getenv("LLM_PRIMARY_PROVIDER", "gemini").strip().lower()
FALLBACK_PROVIDER = os.getenv("LLM_FALLBACK_PROVIDER", "ollama").strip().lower()


def _positive_int(name: str, default: int, *, maximum: int) -> int:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    try:
        parsed = int(value)
    except ValueError as error:
        raise ValueError(f"{name} must be an integer") from error
    if not 1 <= parsed <= maximum:
        raise ValueError(f"{name} must be between 1 and {maximum}")
    return parsed


OLLAMA_NUM_CTX = _positive_int("OLLAMA_NUM_CTX", 2048, maximum=32768)
OLLAMA_NUM_BATCH = _positive_int("OLLAMA_NUM_BATCH", 128, maximum=4096)
OLLAMA_MAX_CONCURRENCY = _positive_int(
    "OLLAMA_MAX_CONCURRENCY", 1, maximum=8
)
OLLAMA_KEEP_ALIVE = os.getenv("OLLAMA_KEEP_ALIVE", "0").strip() or "0"
_LOCAL_MODEL_SEMAPHORE = threading.BoundedSemaphore(OLLAMA_MAX_CONCURRENCY)

_RESOURCE_MARKERS = (
    "out of memory", "cuda", "cudamalloc", "unable to allocate",
    "failed to allocate", "cpu_repack", "buffer of size", "memory pressure",
)


class ProviderExecutionError(RuntimeError):
    """Safe provider failure with no request or credential data in its message."""

    def __init__(
        self, reason: str, *, resource_failure: str | None = None,
        message: str | None = None,
    ):
        super().__init__(message or reason)
        self.reason = reason
        self.resource_failure = resource_failure


def _ollama_module():
    # Importing this module must not contact Ollama or load a local model.
    return importlib.import_module("ollama")


@contextmanager
def _local_model_slot(timeout_seconds: int | None = None):
    wait_seconds = max(0, timeout_seconds) if timeout_seconds is not None else None
    if wait_seconds is None:
        acquired = _LOCAL_MODEL_SEMAPHORE.acquire()
    else:
        acquired = _LOCAL_MODEL_SEMAPHORE.acquire(timeout=wait_seconds)
    if not acquired:
        raise ProviderExecutionError(
            "local_model_busy", resource_failure="local_concurrency_limit"
        )
    try:
        yield
    finally:
        _LOCAL_MODEL_SEMAPHORE.release()


def classify_provider_error(error: Exception) -> tuple[str, str | None]:
    """Map provider exceptions to safe, stable categories for logs and traces."""
    message = str(error).casefold()
    error_name = type(error).__name__.casefold()
    status_code = getattr(error, "status_code", None)

    if isinstance(error, MemoryError) or "memoryerror" in error_name:
        return "resource_exhausted", "model_memory_exhausted"
    if any(marker in message for marker in _RESOURCE_MARKERS):
        return "resource_exhausted", "model_memory_exhausted"
    if "timeout" in error_name or "timeout" in message or "deadline" in message:
        return "provider_timeout", None
    if status_code in {401, 403}:
        return "provider_authentication_failed", None
    if status_code == 429:
        return "provider_rate_limited", None
    if status_code == 404 or "model not found" in message:
        return "provider_model_unavailable", None
    if status_code is not None and status_code >= 500:
        return "provider_unavailable", None
    if any(token in message for token in (
        "connection refused", "connection error", "connecterror",
        "failed to connect", "all connection attempts failed", "offline",
    )):
        return "provider_unavailable", None
    if "json" in error_name or "decode" in error_name or "empty_response" in message:
        return "invalid_structured_response", None
    return "provider_error", None


def _generate_with_ollama(
    system_prompt: str,
    user_prompt: str,
    output_schema: dict,
    timeout_seconds: int | None = None,
    max_output_tokens: int | None = None,
) -> dict:
    options = {
        "temperature": 0,
        "num_ctx": OLLAMA_NUM_CTX,
        "num_batch": OLLAMA_NUM_BATCH,
    }
    if max_output_tokens is not None:
        options["num_predict"] = max_output_tokens

    with _local_model_slot(timeout_seconds):
        ollama = _ollama_module()
        client = ollama.Client(timeout=timeout_seconds) if timeout_seconds else None
        chat = client.chat if client else ollama.chat
        response = chat(
            model=OLLAMA_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            format=output_schema,
            options=options,
            keep_alive=OLLAMA_KEEP_ALIVE,
        )
    content = response.message.content
    if not content:
        raise RuntimeError("empty_response")
    prompt_eval_count = getattr(response, "prompt_eval_count", None)
    eval_count = getattr(response, "eval_count", None)
    if prompt_eval_count is not None or eval_count is not None:
        _REAL_USAGE.set({"tokens_in": prompt_eval_count, "tokens_out": eval_count})
    parsed = json.loads(content)
    record_model_call("ollama", OLLAMA_MODEL)
    return parsed


def _generate_with_gemini(
    system_prompt: str,
    user_prompt: str,
    output_schema: dict,
    timeout_seconds: int | None = None,
    max_output_tokens: int | None = None,
) -> dict:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ProviderExecutionError("provider_not_configured")

    from google import genai
    from google.genai import types

    client_options = {"api_key": api_key}
    if timeout_seconds:
        client_options["http_options"] = types.HttpOptions(
            timeout=timeout_seconds * 1000
        )
    client = genai.Client(**client_options)
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json",
            response_json_schema=output_schema,
            temperature=0,
            **({"max_output_tokens": max_output_tokens}
               if max_output_tokens is not None else {}),
        ),
    )
    if not response.text:
        raise RuntimeError("empty_response")
    usage = getattr(response, "usage_metadata", None)
    if usage:
        in_tok = getattr(usage, "prompt_token_count", None)
        out_tok = getattr(usage, "candidates_token_count", None)
        if in_tok is not None or out_tok is not None:
            _REAL_USAGE.set({"tokens_in": in_tok, "tokens_out": out_tok})
    parsed = json.loads(response.text)
    record_model_call("gemini", GEMINI_MODEL)
    return parsed


PROVIDERS = {
    "gemini": _generate_with_gemini,
    "ollama": _generate_with_ollama,
}


def _model_for(provider: str) -> str:
    return GEMINI_MODEL if provider == "gemini" else OLLAMA_MODEL


def _provider_allowed_for_privacy(provider, privacy_classification, allow_cloud_processing, data_class=None):
    from app.services.llm_policy import canonical_data_class, provider_allowed
    cdclass = canonical_data_class(data_class, privacy_classification)
    return provider_allowed(provider, cdclass, cloud_consent=bool(allow_cloud_processing))


def generate_structured_output(
    system_prompt: str,
    user_prompt: str,
    output_schema: dict,
    provider: str | None = None,
    timeout_seconds: int | None = None,
    max_output_tokens: int | None = None,
    allowed_providers: tuple[str, ...] | list[str] | None = None,
    *,
    privacy_classification: str | None = None,
    allow_cloud_processing: bool | None = None,
    data_class: str | None = None,
) -> dict:
    execution_context = get_model_trace()
    if privacy_classification is None:
        privacy_classification = execution_context.get(
            "privacy_classification", "user_provided"
        )
    if allow_cloud_processing is None:
        allow_cloud_processing = bool(
            execution_context.get("allow_cloud_processing", False)
        )

    # Compute data_class AFTER privacy_classification is defaulted from the trace
    canonical_class = canonical_data_class(data_class, privacy_classification)
    record_prompt(system_prompt)

    provider_options = {}
    if timeout_seconds is not None:
        provider_options["timeout_seconds"] = timeout_seconds
    if max_output_tokens is not None:
        provider_options["max_output_tokens"] = max_output_tokens

    allowed = tuple(allowed_providers) if allowed_providers is not None else tuple(PROVIDERS)
    if not allowed or any(name not in PROVIDERS for name in allowed):
        raise ValueError("Allowed provider policy is empty or contains an unsupported provider")

    def ensure_privacy_allowed(name):
        if not provider_allowed(name, canonical_class, cloud_consent=bool(allow_cloud_processing)):
            if data_class == "CANDIDATE_PROFILE" and name in {"gemini", "cloud"}:
                raise PermissionError("CANDIDATE_PROFILE routing to cloud provider is strictly prohibited")
            raise ProviderExecutionError("cloud_processing_not_authorized")

    def invoke(name):
        started = time.monotonic()
        _REAL_USAGE.set(None)
        router = get_process_router()
        prompt_full = f"{system_prompt}\n\n{user_prompt}"

        # Acquire quota and privacy permit for every provider attempt
        permit = router.acquire(
            task="structured_generation",
            data_class=canonical_class,
            provider=name,
            model=_model_for(name),
            prompt=prompt_full,
            cloud_consent=bool(allow_cloud_processing),
        )

        try:
            result = PROVIDERS[name](
                system_prompt, user_prompt, output_schema, **provider_options
            )
        except ProviderExecutionError as error:
            reason = error.reason
            resource_failure = error.resource_failure
            record_provider_attempt(
                name, _model_for(name), duration_seconds=time.monotonic() - started,
                outcome="failed", failure_reason=reason,
                resource_failure=resource_failure,
            )
            logger.warning(
                "LLM provider failed: provider=%s reason=%s resource_failure=%s",
                name, reason, resource_failure or "none",
            )
            permit.done(status="failed", error=error)
            raise
        except Exception as error:
            reason, resource_failure = classify_provider_error(error)
            record_provider_attempt(
                name, _model_for(name), duration_seconds=time.monotonic() - started,
                outcome="failed", failure_reason=reason,
                resource_failure=resource_failure,
            )
            logger.warning(
                "LLM provider failed: provider=%s reason=%s resource_failure=%s",
                name, reason, resource_failure or "none",
            )
            permit.done(status="failed", error=error)
            raise ProviderExecutionError(
                reason, resource_failure=resource_failure
            ) from error

        record_provider_attempt(
            name, _model_for(name), duration_seconds=time.monotonic() - started,
            outcome="succeeded",
        )
        real_tokens = _REAL_USAGE.get()
        if real_tokens:
            permit.done(
                status="success",
                tokens_in=real_tokens.get("tokens_in"),
                tokens_out=real_tokens.get("tokens_out"),
            )
        else:
            permit.done(status="success")
        return result

    if provider is not None:
        selected = provider.strip().lower()
        if selected not in PROVIDERS:
            raise ValueError(f"Unsupported LLM provider: {selected}")
        if selected not in allowed:
            raise ValueError(f"Provider '{selected}' is not allowed for this agent")
        ensure_privacy_allowed(selected)
        return invoke(selected)

    privacy_allowed = tuple(
        name for name in allowed
        if _provider_allowed_for_privacy(
            name, privacy_classification, allow_cloud_processing, data_class=data_class
        )
    )
    if not privacy_allowed:
        if data_class == "CANDIDATE_PROFILE" and all(p in {"gemini", "cloud"} for p in allowed):
            raise PermissionError("CANDIDATE_PROFILE routing to cloud provider is strictly prohibited")
        raise ProviderExecutionError("privacy_policy_no_provider_available")

    primary = PRIMARY_PROVIDER if PRIMARY_PROVIDER in privacy_allowed else privacy_allowed[0]
    if PRIMARY_PROVIDER in allowed and PRIMARY_PROVIDER not in privacy_allowed:
        record_fallback_reason("cloud_processing_not_authorized")
    fallback = FALLBACK_PROVIDER if FALLBACK_PROVIDER in privacy_allowed else next(
        (name for name in privacy_allowed if name != primary), primary
    )
    order = [primary]
    if fallback != primary:
        order.append(fallback)

    last_error = None
    for index, name in enumerate(order):
        try:
            return invoke(name)
        except ProviderExecutionError as error:
            last_error = error
            if index + 1 < len(order):
                record_fallback_reason(error.reason)
                logger.info(
                    "Falling back between configured providers: from=%s to=%s reason=%s",
                    name, order[index + 1], error.reason,
                )
    if last_error is not None:
        if len(order) > 1:
            raise ProviderExecutionError(
                last_error.reason,
                resource_failure=last_error.resource_failure,
                message=f"Both LLM providers failed: {last_error.reason}",
            )
        raise last_error
    raise ProviderExecutionError("no_provider_attempted")


def check_llm_connection():
    """Probe Ollama only when this diagnostic endpoint is explicitly called."""
    try:
        ollama = _ollama_module()
        result = ollama.list()
        available_models = [model.model for model in result.models]
        model_available = any(
            model_name.split(":", 1)[0] == OLLAMA_MODEL.split(":", 1)[0]
            and (":" not in OLLAMA_MODEL or model_name == OLLAMA_MODEL)
            for model_name in available_models
        )
        return {
            "connected": True,
            "model": OLLAMA_MODEL,
            "model_available": model_available,
            "available_models": available_models,
            "primary_provider": PRIMARY_PROVIDER,
            "fallback_provider": FALLBACK_PROVIDER,
            "gemini_model": GEMINI_MODEL,
            "gemini_key_configured": bool(os.getenv("GEMINI_API_KEY")),
        }
    except Exception as error:
        reason, _ = classify_provider_error(error)
        return {
            "connected": False,
            "model_available": False,
            "error_category": reason,
            "primary_provider": PRIMARY_PROVIDER,
            "fallback_provider": FALLBACK_PROVIDER,
            "gemini_key_configured": bool(os.getenv("GEMINI_API_KEY")),
        }

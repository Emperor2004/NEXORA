import unittest
from unittest.mock import patch

from app.services import llm_service
from app.services.llm_service import ProviderExecutionError
from app.services.model_trace import get_model_trace, reset_model_trace, start_model_trace


class LlmFallbackTests(unittest.TestCase):
    def setUp(self):
        from app.services.quota_governor import get_process_governor
        get_process_governor().set_limits("gemini", "gemini-3.8-flash", rpm=100, tpm=1000000, rpd=10000)
        get_process_governor().set_limits("ollama", "qwen2.5:3b", rpm=100, tpm=1000000, rpd=10000)
    def test_provider_failure_categories_cover_timeouts_api_errors_and_missing_models(self):
        self.assertEqual(
            llm_service.classify_provider_error(TimeoutError("request timed out"))[0],
            "provider_timeout",
        )
        self.assertEqual(
            llm_service.classify_provider_error(
                RuntimeError("model not found")
            )[0],
            "provider_model_unavailable",
        )

        class ApiFailure(RuntimeError):
            status_code = 429

        self.assertEqual(
            llm_service.classify_provider_error(ApiFailure("rate limit"))[0],
            "provider_rate_limited",
        )

    def test_local_concurrency_limit_is_recorded_and_falls_back(self):
        token = start_model_trace(task_name="planner", privacy_classification="public_source_content")

        def local_provider(*_args, **_kwargs):
            with llm_service._local_model_slot(timeout_seconds=0):
                return {"unexpected": True}

        try:
            with (
                patch.object(llm_service, "PRIMARY_PROVIDER", "ollama"),
                patch.object(llm_service, "FALLBACK_PROVIDER", "gemini"),
                patch.object(llm_service, "_LOCAL_MODEL_SEMAPHORE") as semaphore,
                patch.dict(llm_service.PROVIDERS, {
                    "ollama": local_provider,
                    "gemini": lambda *_args, **_kwargs: {"ok": True},
                }),
            ):
                semaphore.acquire.return_value = False
                result = llm_service.generate_structured_output(
                    "system", "public source", {},
                    allowed_providers=("ollama", "gemini"),
                    privacy_classification="public_source_content",
                )
            trace = get_model_trace()
        finally:
            reset_model_trace(token)

        self.assertEqual(result, {"ok": True})
        self.assertEqual(trace["fallback_reason"], "local_model_busy")
        self.assertEqual(trace["resource_failures"], ["local_concurrency_limit"])

    def test_local_memory_failure_falls_back_and_is_classified(self):
        token = start_model_trace(task_name="extractor", privacy_classification="public_source_content")
        try:
            with (
                patch.object(llm_service, "PRIMARY_PROVIDER", "ollama"),
                patch.object(llm_service, "FALLBACK_PROVIDER", "gemini"),
                patch.dict(llm_service.PROVIDERS, {
                    "ollama": lambda *_args, **_kwargs: (_ for _ in ()).throw(
                        RuntimeError("CUDA out of memory; private source snippet")
                    ),
                    "gemini": lambda *_args, **_kwargs: {"ok": True},
                }),
            ):
                result = llm_service.generate_structured_output(
                    "system", "source text", {},
                    allowed_providers=("ollama", "gemini"),
                    privacy_classification="public_source_content",
                )
            trace = get_model_trace()
        finally:
            reset_model_trace(token)

        self.assertEqual(result, {"ok": True})
        self.assertEqual(trace["fallback_reason"], "resource_exhausted")
        self.assertEqual(trace["resource_failures"], ["model_memory_exhausted"])
        self.assertNotIn("private source snippet", str(trace))

    def test_both_provider_failures_return_only_safe_error_category(self):
        with (
            patch.object(llm_service, "PRIMARY_PROVIDER", "gemini"),
            patch.object(llm_service, "FALLBACK_PROVIDER", "ollama"),
            patch.dict(llm_service.PROVIDERS, {
                "gemini": lambda *_args, **_kwargs: (_ for _ in ()).throw(
                    RuntimeError("API key=SECRET and private prompt")
                ),
                "ollama": lambda *_args, **_kwargs: (_ for _ in ()).throw(
                    RuntimeError("connection refused")
                ),
            }),
        ):
            with self.assertRaises(ProviderExecutionError) as raised:
                llm_service.generate_structured_output(
                    "system", "private prompt", {},
                    allowed_providers=("gemini", "ollama"),
                    privacy_classification="public_source_content",
                )

        self.assertEqual(raised.exception.reason, "provider_unavailable")
        self.assertNotIn("SECRET", str(raised.exception))
        self.assertNotIn("private prompt", str(raised.exception))


if __name__ == "__main__":
    unittest.main()

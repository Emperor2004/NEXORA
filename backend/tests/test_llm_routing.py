import unittest
from unittest.mock import patch

from app.services import llm_service
from app.services.model_trace import get_model_trace, reset_model_trace, start_model_trace


class LlmRoutingTests(unittest.TestCase):
    def setUp(self):
        from app.services.quota_governor import get_process_governor
        get_process_governor().set_limits("gemini", "gemini-3.8-flash", rpm=100, tpm=1000000, rpd=10000)
        get_process_governor().set_limits("ollama", "qwen2.5:3b", rpm=100, tpm=1000000, rpd=10000)
    def test_cloud_primary_is_used_when_consent_is_present(self):
        calls = []

        def provider(name):
            def call(*_args, **_kwargs):
                calls.append(name)
                return {"provider": name}
            return call

        with (
            patch.object(llm_service, "PRIMARY_PROVIDER", "gemini"),
            patch.object(llm_service, "FALLBACK_PROVIDER", "ollama"),
            patch.dict(llm_service.PROVIDERS, {
                "gemini": provider("gemini"), "ollama": provider("ollama"),
            }),
        ):
            result = llm_service.generate_structured_output(
                "system", "brief", {},
                allowed_providers=("gemini", "ollama"),
                privacy_classification="user_provided",
                allow_cloud_processing=True,
            )

        self.assertEqual(result, {"provider": "gemini"})
        self.assertEqual(calls, ["gemini"])

    def test_legacy_local_primary_override_is_preserved(self):
        calls = []

        def local(*_args, **_kwargs):
            calls.append("ollama")
            return {"provider": "ollama"}

        with (
            patch.object(llm_service, "PRIMARY_PROVIDER", "ollama"),
            patch.object(llm_service, "FALLBACK_PROVIDER", "gemini"),
            patch.dict(llm_service.PROVIDERS, {
                "gemini": lambda *_args, **_kwargs: calls.append("gemini"),
                "ollama": local,
            }),
        ):
            result = llm_service.generate_structured_output(
                "system", "public listing", {},
                allowed_providers=("gemini", "ollama"),
                privacy_classification="public_source_content",
            )

        self.assertEqual(result, {"provider": "ollama"})
        self.assertEqual(calls, ["ollama"])

    def test_fallback_trace_contains_safe_reason_and_attempt_durations(self):
        trace_token = start_model_trace(task_name="planner")
        try:
            with (
                patch.object(llm_service, "PRIMARY_PROVIDER", "gemini"),
                patch.object(llm_service, "FALLBACK_PROVIDER", "ollama"),
                patch.dict(llm_service.PROVIDERS, {
                    "gemini": lambda *_args, **_kwargs: (_ for _ in ()).throw(
                        TimeoutError("private request text")
                    ),
                    "ollama": lambda *_args, **_kwargs: {"ok": True},
                }),
            ):
                result = llm_service.generate_structured_output(
                    "system", "not logged", {},
                    allowed_providers=("gemini", "ollama"),
                )
            trace = get_model_trace()
        finally:
            reset_model_trace(trace_token)

        self.assertEqual(result, {"ok": True})
        self.assertEqual(trace["fallback_reason"], "provider_timeout")
        self.assertEqual([item["outcome"] for item in trace["provider_attempts"]], ["failed", "succeeded"])
        self.assertTrue(all(item["duration_seconds"] >= 0 for item in trace["provider_attempts"]))
        self.assertNotIn("private request text", str(trace))


if __name__ == "__main__":
    unittest.main()

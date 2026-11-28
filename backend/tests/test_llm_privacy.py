import unittest
from unittest.mock import patch

from app.services import llm_service
from app.services.llm_service import ProviderExecutionError


class LlmPrivacyTests(unittest.TestCase):
    def setUp(self):
        from app.services.quota_governor import get_process_governor
        get_process_governor().set_limits("gemini", "gemini-3.8-flash", rpm=100, tpm=1000000, rpd=10000)
        get_process_governor().set_limits("ollama", "qwen2.5:3b", rpm=100, tpm=1000000, rpd=10000)
    def test_user_brief_without_cloud_consent_routes_only_to_local_provider(self):
        calls = []
        with (
            patch.object(llm_service, "PRIMARY_PROVIDER", "gemini"),
            patch.object(llm_service, "FALLBACK_PROVIDER", "ollama"),
            patch.dict(llm_service.PROVIDERS, {
                "gemini": lambda *_args, **_kwargs: calls.append("gemini"),
                "ollama": lambda *_args, **_kwargs: calls.append("ollama") or {"ok": True},
            }),
        ):
            result = llm_service.generate_structured_output(
                "system", "user brief", {},
                allowed_providers=("gemini", "ollama"),
                privacy_classification="user_provided",
                allow_cloud_processing=False,
            )

        self.assertEqual(result, {"ok": True})
        self.assertEqual(calls, ["ollama"])

    def test_private_candidate_payload_cannot_use_cloud_without_consent(self):
        with patch.dict(llm_service.PROVIDERS, {
            "gemini": lambda *_args, **_kwargs: self.fail("cloud provider was invoked"),
        }, clear=False):
            with self.assertRaises(ProviderExecutionError) as raised:
                llm_service.generate_structured_output(
                    "system", "candidate data", {}, provider="gemini",
                    allowed_providers=("gemini",),
                    privacy_classification="candidate_profile",
                    allow_cloud_processing=False,
                )
        self.assertEqual(raised.exception.reason, "cloud_processing_not_authorized")

    def test_search_brief_consent_does_not_authorize_candidate_profile_transfer(self):
        with patch.dict(llm_service.PROVIDERS, {
            "gemini": lambda *_args, **_kwargs: self.fail("candidate data reached cloud"),
        }, clear=False):
            with self.assertRaises(ProviderExecutionError) as raised:
                llm_service.generate_structured_output(
                    "system", "candidate data", {}, provider="gemini",
                    allowed_providers=("gemini",),
                    privacy_classification="candidate_profile",
                    allow_cloud_processing=True,
                )
        self.assertEqual(raised.exception.reason, "cloud_processing_not_authorized")

    def test_explicit_consent_allows_gemini_for_user_provided_brief(self):
        with patch.dict(llm_service.PROVIDERS, {
            "gemini": lambda *_args, **_kwargs: {"ok": True},
        }, clear=False):
            result = llm_service.generate_structured_output(
                "system", "brief", {}, provider="gemini",
                allowed_providers=("gemini",),
                privacy_classification="user_provided",
                allow_cloud_processing=True,
            )
        self.assertEqual(result, {"ok": True})

    def test_public_source_content_can_use_cloud_without_candidate_consent(self):
        with patch.dict(llm_service.PROVIDERS, {
            "gemini": lambda *_args, **_kwargs: {"ok": True},
        }, clear=False):
            result = llm_service.generate_structured_output(
                "system", "public posting", {}, provider="gemini",
                allowed_providers=("gemini",),
                privacy_classification="public_source_content",
            )
        self.assertEqual(result, {"ok": True})


if __name__ == "__main__":
    unittest.main()

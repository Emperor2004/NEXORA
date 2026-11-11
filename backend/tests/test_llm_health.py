"""Offline readiness checks for the configured local model provider."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.services import llm_service
from app.main import ollama_health


class LlmHealthTests(unittest.TestCase):
    def test_ollama_client_is_not_imported_as_part_of_service_module_startup(self):
        self.assertNotIn("ollama", vars(llm_service))

    def test_reports_connected_when_configured_model_is_installed(self):
        with (
            patch.object(llm_service, "OLLAMA_MODEL", "qwen2.5:3b"),
            patch.object(
                llm_service, "_ollama_module",
                return_value=SimpleNamespace(list=lambda: SimpleNamespace(
                    models=[SimpleNamespace(model="qwen2.5:3b")]
                )),
            ),
        ):
            result = llm_service.check_llm_connection()

        self.assertTrue(result["connected"])
        self.assertTrue(result["model_available"])

    def test_reports_missing_configured_model(self):
        with (
            patch.object(llm_service, "OLLAMA_MODEL", "qwen2.5:3b"),
            patch.object(
                llm_service, "_ollama_module",
                return_value=SimpleNamespace(list=lambda: SimpleNamespace(
                    models=[SimpleNamespace(model="llama3.1:latest")]
                )),
            ),
        ):
            result = llm_service.check_llm_connection()

        self.assertTrue(result["connected"])
        self.assertFalse(result["model_available"])

    def test_provider_connection_failure_is_not_ready(self):
        with patch.object(
            llm_service, "_ollama_module", side_effect=RuntimeError("offline")
        ):
            result = llm_service.check_llm_connection()

        self.assertFalse(result["connected"])
        self.assertFalse(result["model_available"])

    def test_ollama_health_returns_503_when_configured_model_is_missing(self):
        with patch(
            "app.main.check_llm_connection",
            return_value={"connected": True, "model_available": False},
        ):
            with self.assertRaises(HTTPException) as raised:
                ollama_health()

        self.assertEqual(raised.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()

"""Tests for modular FastAPI routes, CORS methods, and quota-status endpoint."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


class ApiRoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmpdir.name) / "test_api.sqlite3")
        self.env_patch = patch.dict(
            os.environ,
            {"NEXORA_DB_PATH": self.db_path, "NEXORA_API_TOKEN": ""},
            clear=False,
        )
        self.env_patch.start()
        self.client = TestClient(app, client=("127.0.0.1", 50000))

    def tearDown(self):
        self.env_patch.stop()
        self.tmpdir.cleanup()

    def test_health_and_root(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "healthy")

    def test_cors_allows_put_for_candidate_facts(self):
        res = self.client.options(
            "/api/candidate-facts",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "PUT",
            },
        )
        self.assertEqual(res.status_code, 200)
        allowed = res.headers.get("access-control-allow-methods", "")
        self.assertIn("PUT", allowed)

    def test_quota_status_does_not_return_hardcoded_limits(self):
        res = self.client.get("/api/system/quota-status")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "operational")
        self.assertFalse(data["limits_configured"])
        self.assertFalse(data["cloud_enabled"])
        self.assertEqual(data["limits"]["gemini"], {"rpm": 0, "tpm": 0, "rpd": 0})

    def test_opportunities_and_applications_roundtrip(self):
        opps = self.client.get("/api/opportunities")
        self.assertEqual(opps.status_code, 200)
        self.assertEqual(opps.json()["opportunities"], [])

        apps = self.client.get("/api/applications")
        self.assertEqual(apps.status_code, 200)
        self.assertEqual(apps.json()["applications"], [])


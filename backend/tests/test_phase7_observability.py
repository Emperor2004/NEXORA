"""Tests for Phase 7: Observability, Run Reports, and Structured Logging."""

import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.services.run_report_service import RunReportService, sanitize_log_message
from app.services.opportunity_store import LocalOpportunityStore


class TestPhase7Observability(unittest.TestCase):

    def test_log_sanitization_removes_emails_and_keys(self):
        msg = "Error contacting hr.team@recruitment.com with key=AIzaSyD-123456789 and phone 555-123-4567"
        sanitized = sanitize_log_message(msg)
        self.assertNotIn("hr.team@recruitment.com", sanitized)
        self.assertIn("[REDACTED_EMAIL]", sanitized)
        self.assertNotIn("AIzaSyD-123456789", sanitized)
        self.assertIn("[REDACTED]", sanitized)
        self.assertNotIn("555-123-4567", sanitized)
        self.assertIn("[REDACTED_PHONE]", sanitized)

    def test_run_report_returns_tier_aggregations(self):
        store = LocalOpportunityStore()
        service = RunReportService(store)
        report = service.get_run_report("non_existent_run_id")
        self.assertEqual(report["run_id"], "non_existent_run_id")
        self.assertEqual(report["status"], "not_found")
        self.assertIn("calls_by_provider", report)
        self.assertIn("tokens_by_provider", report)
        self.assertIn("source_outcomes", report)


if __name__ == "__main__":
    unittest.main()

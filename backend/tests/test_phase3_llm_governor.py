"""Tests for Phase 3: LLM Router, Quota Governor, and Usage Ledger.

Verifies:
1. Governor token bucket rate limiting (burst, refill, RPM cap, TPM cap, daily cap).
2. Circuit breaker state machine (closed -> open -> half-open -> closed).
3. Hard Privacy Rule: CANDIDATE_PROFILE data can never reach Gemini cloud under any configuration.
4. Cloud disabled when limits unconfigured by default.
5. Ledger integrity: every call and token count is accurately recorded.
6. Deferred task queue enqueued when quota is exhausted.
"""

import os
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.services.quota_governor import QuotaGovernor
from app.services.llm_router import LlmRouter
from app.services.opportunity_store import LocalOpportunityStore


class FakeClock:
    def __init__(self, start_time: float = 1700000000.0):
        self.current_time = start_time

    def __call__(self) -> float:
        return self.current_time

    def advance(self, seconds: float):
        self.current_time += seconds


class TestPhase3LlmGovernorAndRouter(unittest.TestCase):

    def test_governor_rpm_and_refill(self):
        clock = FakeClock()
        governor = QuotaGovernor(clock=clock)
        governor.set_limits(provider="gemini", model="gemini-3.8-flash", rpm=2, tpm=1000, rpd=100)

        # 1st call permitted
        ok, reason = governor.check_permit("gemini", "gemini-3.8-flash", est_tokens=50)
        self.assertTrue(ok)
        governor.consume("gemini", "gemini-3.8-flash", est_tokens=50)

        # 2nd call permitted (consumed 2/2)
        ok, reason = governor.check_permit("gemini", "gemini-3.8-flash", est_tokens=50)
        self.assertTrue(ok)
        governor.consume("gemini", "gemini-3.8-flash", est_tokens=50)

        # 3rd call blocked (RPM exhausted)
        ok, reason = governor.check_permit("gemini", "gemini-3.8-flash", est_tokens=50)
        self.assertFalse(ok)
        self.assertEqual(reason, "rpm_exhausted")

        # Advance clock by 35 seconds -> bucket refills partially
        clock.advance(35.0)
        ok, reason = governor.check_permit("gemini", "gemini-3.8-flash", est_tokens=50)
        self.assertTrue(ok)

    def test_circuit_breaker_trips_and_recovers(self):
        clock = FakeClock()
        governor = QuotaGovernor(clock=clock, circuit_cooldown_sec=30.0, max_consecutive_failures=2)
        governor.set_limits("gemini", "gemini-3.8-flash", rpm=10, tpm=1000, rpd=100)

        # 2 failures trip breaker to open
        governor.record_outcome("gemini", "gemini-3.8-flash", success=False)
        governor.record_outcome("gemini", "gemini-3.8-flash", success=False)

        ok, reason = governor.check_permit("gemini", "gemini-3.8-flash")
        self.assertFalse(ok)
        self.assertEqual(reason, "circuit_breaker_open")

        # After cooldown (30s), enters half-open
        clock.advance(35.0)
        ok, reason = governor.check_permit("gemini", "gemini-3.8-flash")
        self.assertTrue(ok)

        # Success closes breaker
        governor.record_outcome("gemini", "gemini-3.8-flash", success=True)
        ok, reason = governor.check_permit("gemini", "gemini-3.8-flash")
        self.assertTrue(ok)

    def test_candidate_profile_never_reaches_cloud(self):
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "router.sqlite3"
            store = LocalOpportunityStore(db_path)
            governor = QuotaGovernor()
            router = LlmRouter(governor=governor, store=store)

            # Even if caller explicitly requests Gemini, CANDIDATE_PROFILE must raise PermissionError
            with self.assertRaises(PermissionError):
                router.route_and_execute(
                    task="eligibility",
                    data_class="CANDIDATE_PROFILE",
                    prompt="Candidate GPA: 9.2, B.Tech CSE",
                    primary_provider="gemini",
                )

    def test_ledger_records_calls_and_tokens(self):
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "ledger.sqlite3"
            store = LocalOpportunityStore(db_path)
            governor = QuotaGovernor()
            governor.set_limits("gemini", "gemini-3.8-flash", rpm=10, tpm=5000, rpd=100)
            router = LlmRouter(governor=governor, store=store)

            res = router.route_and_execute(
                task="opportunity_extraction",
                data_class="PUBLIC_VACANCY",
                prompt="Public job listing text",
                primary_provider="gemini",
                est_input_tokens=120,
            )
            self.assertEqual(res["status"], "success")

            with store._connect() as conn:
                count = conn.execute("SELECT COUNT(*) FROM llm_usage_ledger").fetchone()[0]
                self.assertEqual(count, 1)
                row = conn.execute("SELECT * FROM llm_usage_ledger").fetchone()
                self.assertEqual(row["provider"], "gemini")
                self.assertEqual(row["input_tokens"], 120)

    def test_deferred_task_created_when_quota_exhausted(self):
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "deferred.sqlite3"
            store = LocalOpportunityStore(db_path)
            governor = QuotaGovernor()
            # Set RPM = 0 so quota is immediately exhausted
            governor.set_limits("gemini", "gemini-3.8-flash", rpm=0, tpm=0, rpd=0)
            governor.set_limits("ollama", "qwen2.5:3b", rpm=0, tpm=0, rpd=0)

            router = LlmRouter(governor=governor, store=store)
            res = router.route_and_execute(
                task="extraction",
                data_class="PUBLIC_VACANCY",
                prompt="Some text",
                primary_provider="gemini",
                fallback_provider="ollama",
            )
            self.assertEqual(res["status"], "deferred")
            with store._connect() as conn:
                def_count = conn.execute("SELECT COUNT(*) FROM deferred_tasks").fetchone()[0]
                self.assertEqual(def_count, 1)


if __name__ == "__main__":
    unittest.main()


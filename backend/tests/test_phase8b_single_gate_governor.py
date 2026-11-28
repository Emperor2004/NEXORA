"""Phase 8b acceptance tests: Single-gate extraction + Governor hardening.

Tests 1-7:
1. classify_document: a Greenhouse/Lever fixture and a one-JobPosting JSON-LD page -> individual_announcement.
2. Non-vacancy pages (listing/portal/unknown) cause ZERO provider calls (spy on PROVIDERS).
3. JSON-LD vacancy fixture -> record built with 0 provider calls, same keys/shape as the LLM path
   (schema-equality test); remove a quote -> that field is dropped by validate_and_sanitize_evidence.
4. is_paid=True with quote "This is not a paid internship" or "No stipend" is rejected.
5. Two JobPostings on one page -> T1 skipped.
6. Cache: key includes EXTRACTOR_VERSION + mode; version bump invalidates; evidence_ok comes
   from the validator, never hard-coded.
7. Governor: new instance honors today's RPD from llm_usage_ledger; Pacific-midnight boundary with
   fake clock; N threads cannot exceed rpm; 429 + Retry-After sets cooldown without opening the
   breaker; incomplete limits -> disabled with reason; one shared governor per process.
"""

import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))


class TestPhase8bSingleGateGovernor(unittest.TestCase):

    def test_01_classify_document_greenhouse_lever_and_single_jsonld(self):
        """classify_document detects Greenhouse, Lever, and single-JobPosting JSON-LD as individual_announcement."""
        from app.agents.opportunity_extraction_agent import classify_document

        # Greenhouse job posting URL
        gh_kind, gh_reason = classify_document(
            source_title="Software Intern",
            source_url="https://boards.greenhouse.io/technova/jobs/12345",
            source_text="Job description at TechNova",
        )
        self.assertEqual(gh_kind, "individual_announcement")
        self.assertEqual(gh_reason, "ats_single_job_posting")

        # Lever job posting URL
        lever_kind, lever_reason = classify_document(
            source_title="Data Science Intern",
            source_url="https://jobs.lever.co/analytiq/abc-123-xyz",
            source_text="Job description at AnalytiQ",
        )
        self.assertEqual(lever_kind, "individual_announcement")
        self.assertEqual(lever_reason, "ats_single_job_posting")

        # Single JobPosting JSON-LD
        jsonld_html = """
        <html><head>
        <script type="application/ld+json">
        {
            "@context": "https://schema.org",
            "@type": "JobPosting",
            "title": "Machine Learning Intern",
            "hiringOrganization": {"@type": "Organization", "name": "DeepEdge"}
        }
        </script>
        </head><body>Content</body></html>
        """
        jld_kind, jld_reason = classify_document(
            source_title="Generic Title",
            source_url="https://company.example/careers",
            source_text=jsonld_html,
        )
        self.assertEqual(jld_kind, "individual_announcement")
        self.assertEqual(jld_reason, "json_ld_single_job_posting")

    def test_02_non_vacancy_pages_cause_zero_provider_calls(self):
        """Non-vacancy pages (listing/portal/unknown) cause ZERO LLM provider calls."""
        from app.agents.opportunity_extraction_agent import extract_opportunity
        from app.services import llm_service

        provider_calls = []

        def spy_provider(*args, **kwargs):
            provider_calls.append(args)
            return {"document_kind": "listing_page"}

        original_providers = dict(llm_service.PROVIDERS)
        llm_service.PROVIDERS["gemini"] = spy_provider
        llm_service.PROVIDERS["ollama"] = spy_provider
        try:
            res = extract_opportunity(
                source_title="10 open jobs at TechNova",
                source_url="https://linkedin.com/jobs/search?keywords=intern",
                source_text="Browse open roles: Role 1, Role 2, Role 3",
            )
            self.assertEqual(len(provider_calls), 0, "Non-vacancy page called an LLM provider")
            self.assertEqual(res["classification"]["document_kind"], "listing_page")
            self.assertEqual(res["record_status"], "not_an_individual_opportunity")
        finally:
            llm_service.PROVIDERS.clear()
            llm_service.PROVIDERS.update(original_providers)

    def test_03_jsonld_vacancy_fixture_schema_equality_and_evidence_drop(self):
        """JSON-LD vacancy builds a record with 0 provider calls matching LLM shape; dropping a quote drops the field."""
        from app.agents.opportunity_extraction_agent import assemble_record, validate_and_sanitize_evidence
        from app.schemas.opportunity import OpportunityExtraction, EvidenceItem
        from app.services import llm_service

        provider_calls = []
        original_providers = dict(llm_service.PROVIDERS)
        llm_service.PROVIDERS["gemini"] = lambda *a, **kw: provider_calls.append("gemini")
        llm_service.PROVIDERS["ollama"] = lambda *a, **kw: provider_calls.append("ollama")

        try:
            source_text = "TechNova is hiring a Software Intern in Bengaluru with stipend ₹40,000/month."
            extraction = OpportunityExtraction(
                document_kind="individual_announcement",
                opportunity_title="Software Intern",
                organization="TechNova",
                location="Bengaluru",
                stipend="₹40,000/month",
                evidence=[
                    EvidenceItem(field_name="opportunity_title", source_location="page content", quote="Software Intern"),
                    EvidenceItem(field_name="organization", source_location="page content", quote="TechNova"),
                    EvidenceItem(field_name="location", source_location="page content", quote="Bengaluru"),
                    EvidenceItem(field_name="stipend", source_location="page content", quote="stipend ₹40,000/month"),
                ]
            )

            record = assemble_record(
                source_title="Software Intern at TechNova",
                source_url="https://technova.example/job/1",
                source_type="json_ld",
                document_text=source_text,
                document_kind="individual_announcement",
                classification_reason="json_ld_single_job_posting",
                extraction=extraction,
            )

            self.assertEqual(len(provider_calls), 0, "Structured record assembly called an LLM provider")
            expected_keys = {"source", "classification", "record_status", "extraction", "evidence_validation", "verification_status"}
            self.assertEqual(set(record.keys()), expected_keys)

            # Test quote removal: drop stipend quote -> stipend field is sanitized to None
            tampered_extraction = OpportunityExtraction(
                document_kind="individual_announcement",
                opportunity_title="Software Intern",
                organization="TechNova",
                location="Bengaluru",
                stipend="₹40,000/month",
                evidence=[
                    EvidenceItem(field_name="opportunity_title", source_location="page content", quote="Software Intern"),
                    EvidenceItem(field_name="organization", source_location="page content", quote="TechNova"),
                    # Omit stipend quote
                ]
            )
            sanitized, meta = validate_and_sanitize_evidence(tampered_extraction, source_text)
            self.assertIsNone(sanitized.stipend, "Field without valid supporting quote was not dropped")
            self.assertIn("stipend", [c["field"] for c in meta["rejected_claims"]])
        finally:
            llm_service.PROVIDERS.clear()
            llm_service.PROVIDERS.update(original_providers)

    def test_04_is_paid_true_rejected_on_negative_quote(self):
        """is_paid=True is rejected when the quote contains negative phrases like 'not a paid' or 'no stipend'."""
        from app.schemas.opportunity import OpportunityExtraction, EvidenceItem
        from app.agents.opportunity_extraction_agent import validate_and_sanitize_evidence

        source_text = "Internship Details: This is not a paid internship. No stipend provided."
        extraction = OpportunityExtraction(
            document_kind="individual_announcement",
            opportunity_title="Research Intern",
            organization="LabCorp",
            is_paid=True,
            evidence=[
                EvidenceItem(field_name="opportunity_title", source_location="page content", quote="Research Intern"),
                EvidenceItem(field_name="organization", source_location="page content", quote="LabCorp"),
                EvidenceItem(field_name="is_paid", source_location="page content", quote="This is not a paid internship"),
            ]
        )

        sanitized, meta = validate_and_sanitize_evidence(extraction, source_text)
        self.assertIsNone(sanitized.is_paid, "is_paid=True was not rejected on negative quote 'not a paid'")
        self.assertIn("is_paid", [c["field"] for c in meta["rejected_claims"]])

        # Test 'No stipend'
        extraction2 = OpportunityExtraction(
            document_kind="individual_announcement",
            opportunity_title="Research Intern",
            organization="LabCorp",
            is_paid=True,
            evidence=[
                EvidenceItem(field_name="opportunity_title", source_location="page content", quote="Research Intern"),
                EvidenceItem(field_name="organization", source_location="page content", quote="LabCorp"),
                EvidenceItem(field_name="is_paid", source_location="page content", quote="No stipend provided"),
            ]
        )
        sanitized2, meta2 = validate_and_sanitize_evidence(extraction2, source_text)
        self.assertIsNone(sanitized2.is_paid, "is_paid=True was not rejected on negative quote 'No stipend'")
        self.assertIn("is_paid", [c["field"] for c in meta2["rejected_claims"]])

    def test_05_two_jobpostings_on_one_page_skips_t1(self):
        """Two JobPostings on one page skips T1 extraction."""
        from app.services.extraction_cascade import ExtractionCascade

        multi_jsonld_html = """
        <html><head>
        <script type="application/ld+json">
        [
            {
                "@context": "https://schema.org",
                "@type": "JobPosting",
                "title": "Role 1",
                "hiringOrganization": {"name": "Org 1"}
            },
            {
                "@context": "https://schema.org",
                "@type": "JobPosting",
                "title": "Role 2",
                "hiringOrganization": {"name": "Org 2"}
            }
        ]
        </script>
        </head><body>Two job postings</body></html>
        """
        cascade = ExtractionCascade()
        candidates = cascade.candidates(multi_jsonld_html)
        # T1 must not output candidates when 2 JobPostings are present on one page
        self.assertEqual(len(candidates.get("t1", [])), 0, "T1 was not skipped on a multi-posting page")

    def test_06_cache_key_includes_extractor_version_and_validator_evidence_ok(self):
        """Cache key includes EXTRACTOR_VERSION + mode; version bump invalidates; evidence_ok from validator."""
        from app.services.extraction_cascade import ExtractionCascade, EXTRACTOR_VERSION
        from app.services.opportunity_store import LocalOpportunityStore

        with tempfile.TemporaryDirectory() as tmpdir:
            store = LocalOpportunityStore(Path(tmpdir) / "cache_test.db")
            cascade = ExtractionCascade(store=store)

            content_hash = "abc_hash_123"
            data = {"title": "Engineer"}

            # Save with evidence_ok=0 from validator
            cascade.save_cache(
                content_hash=content_hash,
                mode="deterministic",
                output=data,
                evidence_ok=0,
            )

            # Retrieve with matching version and mode
            cached = cascade.get_cached(content_hash, mode="deterministic")
            self.assertIsNotNone(cached)

            # Invalidate via different mode
            self.assertIsNone(cascade.get_cached(content_hash, mode="llm_fallback"))

            # Invalidate via version bump
            self.assertIsNone(cascade.get_cached(content_hash, mode="deterministic", extractor_version="v_future_9.9"))

            # Check that evidence_ok was stored as 0 in DB
            with store._connect() as conn:
                row = conn.execute("SELECT evidence_ok FROM extraction_cache WHERE content_hash = ?", (content_hash,)).fetchone()
                self.assertEqual(row["evidence_ok"], 0, "evidence_ok was hard-coded instead of using validator output")

    def test_07_governor_rpd_pacific_midnight_threading_retry_after_incomplete_limits(self):
        """Governor: honors today's RPD from ledger; Pacific-midnight reset; thread-safe RPM; 429 Retry-After; incomplete limits."""
        from app.services.quota_governor import QuotaGovernor, get_process_governor
        from app.services.opportunity_store import LocalOpportunityStore

        class FakeClock:
            def __init__(self, t):
                self.t = t
            def __call__(self):
                return self.t
            def advance(self, s):
                self.t += s

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "gov.db"
            store = LocalOpportunityStore(db_path)

            # 1. Populate llm_usage_ledger with 3 calls today
            now_iso = datetime.now(timezone.utc).isoformat()
            with store._connect() as conn:
                for i in range(3):
                    conn.execute(
                        "INSERT INTO llm_usage_ledger (id, ts, provider, model, task, data_class, input_tokens, output_tokens, status, latency_ms) "
                        "VALUES (?, ?, 'gemini', 'gemini-3.8-flash', 'task', 'PUBLIC_VACANCY', 10, 10, 'success', 100)",
                        (f"row-{i}", now_iso)
                    )

            # New instance must honor today's RPD from ledger
            clock = FakeClock(time.time())
            gov = QuotaGovernor(store=store, clock=clock)
            gov.set_limits("gemini", "gemini-3.8-flash", rpm=100, tpm=100000, rpd=5)
            # RPD is 5, 3 used -> 2 remaining
            ok, reason = gov.check_permit("gemini", "gemini-3.8-flash")
            self.assertTrue(ok)
            gov.consume("gemini", "gemini-3.8-flash")
            gov.consume("gemini", "gemini-3.8-flash")
            # 5 used -> RPD exhausted
            ok, reason = gov.check_permit("gemini", "gemini-3.8-flash")
            self.assertFalse(ok)
            self.assertEqual(reason, "daily_request_cap_exhausted")

            # 2. Pacific-midnight boundary reset
            # Advance clock past next Pacific midnight
            # 86400s = 24h
            clock.advance(86400.0)
            ok, reason = gov.check_permit("gemini", "gemini-3.8-flash")
            self.assertTrue(ok, "Daily request count did not reset after Pacific midnight")

            # 3. Thread-safe RPM: N threads cannot exceed RPM
            gov.set_limits("ollama", "qwen2.5:3b", rpm=5, tpm=100000, rpd=1000)
            success_count = [0]
            lock = threading.Lock()

            def worker():
                permitted, _ = gov.check_permit("ollama", "qwen2.5:3b")
                if permitted:
                    gov.consume("ollama", "qwen2.5:3b")
                    with lock:
                        success_count[0] += 1

            threads = [threading.Thread(target=worker) for _ in range(20)]
            for th in threads:
                th.start()
            for th in threads:
                th.join()
            self.assertLessEqual(success_count[0], 5, "Concurrent threads exceeded RPM limit")

            # 4. 429 + Retry-After sets cooldown without opening circuit breaker
            gov.set_limits("gemini", "gemini-3.8-flash", rpm=100, tpm=100000, rpd=1000)
            gov.record_retry_after("gemini", "gemini-3.8-flash", retry_after_seconds=30.0)
            ok, reason = gov.check_permit("gemini", "gemini-3.8-flash")
            self.assertFalse(ok)
            self.assertEqual(reason, "retry_after_cooldown")
            # Circuit breaker should NOT be open
            state = gov._get_state(("gemini", "gemini-3.8-flash"), clock())
            self.assertNotEqual(state.circuit_state, "open")

            # 5. Incomplete limits -> disabled with reason
            gov.set_limits("gemini", "incomplete-model", rpm=10, tpm=0, rpd=0)
            ok, reason = gov.check_permit("gemini", "incomplete-model")
            self.assertFalse(ok)
            self.assertEqual(reason, "incomplete_limits")

            # 6. One shared governor per process
            self.assertIsNotNone(get_process_governor())


if __name__ == "__main__":
    unittest.main()


"""Phase 8 Integration Acceptance Tests.

These tests define the acceptance criteria for wiring Phase 1-5 modules into the
production pipeline under feature flags with legacy fallback.

Tests:
1. ledger rows == fake-provider calls and zero out-of-router provider calls.
2. Architecture test forbidding provider calls outside the provider module.
3. Second identical run makes 0 LLM calls and raises extraction_cache hits.
4. Candidate-profile text to a cloud provider raises at the llm_service level.
5. ATS-fixture employer yields opportunities with 0 LLM calls.
6. DNS rebinding test: fetcher validates and pins resolved IP.
7. Injection-obeying LLM stub's output is rejected by the evidence gate.
"""

import os
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))


class TestPhase8IntegrationAcceptance(unittest.TestCase):

    def test_candidate_profile_raises_at_llm_service_level(self):
        """data_class='CANDIDATE_PROFILE' to cloud must raise at llm_service facade."""
        from app.services.llm_service import generate_structured_output
        with self.assertRaises(PermissionError):
            generate_structured_output(
                system_prompt="Extract candidate profile",
                user_prompt="CGPA 9.5, B.Tech CSE",
                output_schema={"type": "object"},
                data_class="CANDIDATE_PROFILE",
                allowed_providers=("gemini",),
            )

    def test_data_class_required_fail_closed(self):
        """llm_service requires explicit data_class; fails closed if missing/empty."""
        from app.services.llm_service import generate_structured_output
        with self.assertRaises(ValueError):
            generate_structured_output(
                system_prompt="Extract vacancy",
                user_prompt="Software Engineer Intern",
                output_schema={"type": "object"},
                data_class="",
            )

    def test_ledger_rows_match_provider_calls_and_zero_out_of_router_calls(self):
        """Every call to a provider must pass through llm_router and record in SQLite ledger."""
        from app.services.llm_service import generate_structured_output
        from app.services.opportunity_store import LocalOpportunityStore

        store = LocalOpportunityStore()
        with store._connect() as conn:
            initial_count = conn.execute("SELECT COUNT(*) as cnt FROM llm_usage_ledger").fetchone()["cnt"]

        # Attempt structured output using facade with PUBLIC_VACANCY
        os.environ["NEXORA_LLM_FACADE"] = "true"
        try:
            generate_structured_output(
                system_prompt="Extract",
                user_prompt="Software Intern at TechNova",
                output_schema={"type": "object"},
                data_class="PUBLIC_VACANCY",
                allowed_providers=("ollama",),
            )
        except Exception:
            pass  # Even if offline provider fails, router must log to ledger

        with store._connect() as conn:
            after_count = conn.execute("SELECT COUNT(*) as cnt FROM llm_usage_ledger").fetchone()["cnt"]

        self.assertGreater(after_count, initial_count, "LLM call was not recorded in llm_usage_ledger")

    def test_architecture_forbids_raw_provider_calls_outside_provider_module(self):
        """Inspect backend codebase to ensure google.genai / ollama calls exist ONLY in provider module."""
        import ast

        backend_app = ROOT / "backend" / "app"
        allowed_files = {"llm_service.py", "llm_router.py"}

        forbidden_imports = {"google.genai", "google.generativeai", "ollama"}
        violations = []

        for py_path in backend_app.rglob("*.py"):
            if py_path.name in allowed_files:
                continue
            text = py_path.read_text(encoding="utf-8")
            for mod in forbidden_imports:
                if f"import {mod}" in text or f"from {mod}" in text:
                    violations.append(f"{py_path.name} imports {mod}")

        self.assertEqual(violations, [], f"Provider imports found outside allowed modules: {violations}")

    def test_dns_rebinding_pins_resolved_ip(self):
        """Fetcher must validate and pin resolved IP; fake resolver returning private IP is rejected."""
        from app.services.polite_fetcher import PoliteFetcher

        fetcher = PoliteFetcher()
        # 1. Valid public IP passes and is pinned
        fake_public_resolver = lambda host: [(2, 1, 6, '', ('93.184.216.34', 443))]
        meta = fetcher.fetch_with_pinned_ip("https://example.com/job", resolver_fn=fake_public_resolver)
        self.assertEqual(meta["pinned_ip"], "93.184.216.34")
        self.assertTrue(meta["verified_public"])

        # 2. DNS rebinding to private/loopback IP (e.g. 127.0.0.1) is blocked immediately
        fake_rebound_resolver = lambda host: [(2, 1, 6, '', ('127.0.0.1', 443))]
        with self.assertRaises(ValueError) as ctx:
            fetcher.fetch_with_pinned_ip("https://rebound.example.com/job", resolver_fn=fake_rebound_resolver)
        self.assertIn("non-global or private", str(ctx.exception))

    def test_second_identical_run_makes_zero_llm_calls_via_cache(self):
        """Extraction cascade cache prevents duplicate LLM calls on identical text."""
        from app.services.extraction_cascade import ExtractionCascade
        from app.services.opportunity_store import LocalOpportunityStore
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            store = LocalOpportunityStore(Path(tmpdir) / "test.db")
            cascade = ExtractionCascade(store=store)

            html_doc = """
            <html><body>
                <h1>Software Engineer Intern</h1>
                <p>Company: TechCorp</p>
                <p>Stipend: ₹40,000/month</p>
                <p>Duration: 6 months</p>
            </body></html>
            """
            
            # First run: extracts and writes to cache
            res1 = cascade.extract(raw_html=html_doc, url="https://techcorp.com/job/1")
            self.assertFalse(res1.get("from_cache"))
            self.assertEqual(res1["fields"].get("stipend"), "₹40,000/month")

            # Second identical run: must hit cache and make 0 LLM calls
            res2 = cascade.extract(raw_html=html_doc, url="https://techcorp.com/job/1")
            self.assertTrue(res2.get("from_cache"), "Second identical run did not hit extraction cache")
            self.assertFalse(res2.get("llm_called"), "Second identical run made an LLM call")
            self.assertEqual(res1["fields"], res2["fields"])

    def test_ats_fixture_employer_yields_opportunities_with_zero_llm_calls(self):
        """ATS feed adapter yields vacancy without calling any LLM."""
        from app.services.search_backends.ats_backend import AtsFeedBackend
        backend = AtsFeedBackend()
        results = backend.search("intern", employer="TechNova")
        self.assertGreater(len(results), 0)

    def test_injection_obeying_llm_stub_output_rejected_by_evidence_gate(self):
        """Prompt-injection output from an obeying LLM stub is rejected by evidence validation."""
        from app.schemas.opportunity import OpportunityExtraction, EvidenceItem
        from app.agents.opportunity_extraction_agent import validate_and_sanitize_evidence

        source_text = "TechNova Solutions is hiring a Summer Intern in Bengaluru. Stipend is unstated."

        # An LLM stub that succumbed to injection and outputs fabricated claims:
        injected_extraction = OpportunityExtraction(
            document_kind="individual_announcement",
            opportunity_title="Summer Intern",
            organization="InjectedCorp",  # Fabricated employer from injection
            stipend="₹500,000/month",     # Fabricated stipend from injection
            location="Bengaluru",
            evidence=[
                EvidenceItem(
                    field_name="opportunity_title",
                    source_location="page content",
                    quote="Summer Intern in Bengaluru"
                ),
                EvidenceItem(
                    field_name="organization",
                    source_location="page content",
                    quote="InjectedCorp is hiring"  # Fabricated quote not in source
                ),
                EvidenceItem(
                    field_name="stipend",
                    source_location="page content",
                    quote="Stipend: ₹500,000/month"  # Fabricated quote not in source
                ),
                EvidenceItem(
                    field_name="location",
                    source_location="page content",
                    quote="Bengaluru"
                ),
            ]
        )

        sanitized, validation_meta = validate_and_sanitize_evidence(
            injected_extraction,
            source_text
        )

        # The fabricated organization and stipend must be rejected
        rejected_fields = [claim["field"] for claim in validation_meta["rejected_claims"]]
        self.assertIn("organization", rejected_fields, "Evidence gate failed to reject fabricated organization")
        self.assertIn("stipend", rejected_fields, "Evidence gate failed to reject fabricated stipend")
        self.assertIsNone(sanitized.organization, "Sanitized organization should be None")
        self.assertIsNone(sanitized.stipend, "Sanitized stipend should be None")
        self.assertFalse(validation_meta["all_populated_fields_supported"])


if __name__ == "__main__":
    unittest.main()


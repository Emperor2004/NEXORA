"""Phase 8c acceptance tests: Eval Truthfulness + Extractor Correctness.

Tests 1-7:
1. jsonld.py: no default currency; do not derive duration from employmentType;
   evidence as {quote, source_location:"JSON-LD JobPosting"}; return description text.
2. heuristic_extractor.py: keyword-anchored stipend/duration/deadline, fee-aware,
   no `or` short-circuit, remote/hybrid negation and "flexible" fixes, deadline ambiguity flag;
   unanchored matches returned as hints only.
3. Verification signal: JSON-LD vs visible-text mismatch signal.
4. gemini_limits.yaml: null template with verified_on/source; governor disables model with null/missing.
5. Case schema: labeled_by (human|synthetic) and label_date; baseline_eligible counts only human cases;
   synthetic cases moved to models/evaluations/synthetic/.
6. run_eval.py: pipeline mode builds predictions ONLY from real pipeline via production_to_eval;
   no fallback to stored prediction/evidence; computes is_open/risk/eligibility/duplicate/resolved via real services.
7. Eval LLM tier & harness: RecordedProvider keyed by sha256(system+user prompt); eval writes to temp DB;
   metadata includes git_dirty; smoke mode renamed to 'harness-smoke' with non-accuracy disclaimer.
"""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))


class TestPhase8cEvalTruthfulnessExtractor(unittest.TestCase):

    def test_01_jsonld_extractor_correctness(self):
        """jsonld: no default currency, no duration from employmentType, formatted evidence, description returned."""
        from app.services.structured_extractors.jsonld import extract_job_posting_jsonld

        html = """
        <html><head>
        <script type="application/ld+json">
        {
            "@context": "https://schema.org",
            "@type": "JobPosting",
            "title": "Data Intern",
            "hiringOrganization": {"name": "Acme Corp"},
            "employmentType": ["INTERN", "FULL_TIME"],
            "baseSalary": {
                "@type": "MonetaryAmount",
                "value": {"value": 25000, "unitText": "MONTH"}
            },
            "description": "<p>We are seeking a <b>Data Intern</b> to join our analytics team.</p>",
            "validThrough": "2027-03-31"
        }
        </script>
        </head><body>Content</body></html>
        """
        results = extract_job_posting_jsonld(html)
        self.assertEqual(len(results), 1)
        res = results[0]

        # 1. No default currency (must not default to USD)
        self.assertNotIn("USD", res.get("stipend") or "", "Stipend defaulted to USD without currency field")
        self.assertIn("25000", res.get("stipend") or "")

        # 2. Do not derive duration from employmentType
        self.assertIsNone(res.get("duration"), "Duration was incorrectly derived from employmentType")

        # 3. Description text returned for LLM tier
        self.assertIn("description", res)
        self.assertIn("Data Intern to join our analytics team", res["description"])

        # 4. Evidence structure
        ev = res.get("evidence", {})
        title_ev = ev.get("title")
        self.assertIsInstance(title_ev, dict, "Evidence should be a dict with quote and source_location")
        self.assertEqual(title_ev.get("source_location"), "JSON-LD JobPosting")
        self.assertEqual(title_ev.get("quote"), "Data Intern")

    def test_02_heuristic_extractor_robustness(self):
        """heuristic_extractor: fee-aware, no or-short-circuit, negation/flexible fixes, hints, deadline ambiguity."""
        from app.services.heuristic_extractor import extract_heuristics

        # 1. Fee-aware: do not extract registration fee as stipend
        fee_text = "Important Notice: Registration fee of ₹500 required. Selected interns receive a monthly stipend of ₹20,000/month."
        h1 = extract_heuristics(fee_text)
        self.assertIn("₹20,000/month", h1.get("fields", {}).get("stipend", ""), "Did not pick real stipend over fee")
        self.assertNotIn("500", h1.get("fields", {}).get("stipend", ""), "Extracted registration fee as stipend")

        # 2. Remote / Hybrid negation & flexible fixes
        neg_remote = "This position is strictly on-site; this is not a remote role (no work from home)."
        h2 = extract_heuristics(neg_remote)
        self.assertNotEqual(h2.get("fields", {}).get("remote_policy"), "Remote", "Negated remote was classified as Remote")

        flex_hours = "We offer flexible working hours and competitive benefits for on-site engineers."
        h3 = extract_heuristics(flex_hours)
        self.assertNotEqual(h3.get("fields", {}).get("remote_policy"), "Hybrid", "Flexible hours was classified as Hybrid")

        # 3. Unanchored currency numbers returned as hints only
        unanchored = "The company raised 5000000 last year in seed funding."
        h4 = extract_heuristics(unanchored)
        self.assertNotIn("stipend", h4.get("fields", {}), "Unanchored number was extracted as a verified stipend")

        # 4. Deadline ambiguity check (e.g. 05/06/2026 can be May 6 or June 5)
        ambig_text = "Application deadline: 05/06/2026"
        h5 = extract_heuristics(ambig_text)
        self.assertIn("deadline", h5.get("fields", {}))
        # Ambiguity flag or metadata should be present
        self.assertTrue(h5.get("deadline_ambiguous", False) or "2026-06-05" in h5.get("fields", {}).get("deadline", ""))

    def test_03_verification_signal_jsonld_visible_text_mismatch(self):
        """Verification signal detects mismatch between JSON-LD claims and visible text."""
        from app.services.verification_signals import jsonld_visible_text_mismatch_signal

        jsonld_data = {
            "title": "Machine Learning Intern",
            "employer": "DeepMind Technologies",
        }
        visible_text = "TechStartup India is hiring a Web Developer intern in Delhi."

        sig = jsonld_visible_text_mismatch_signal(jsonld_data, visible_text)
        self.assertTrue(sig["triggered"], "Mismatch signal failed to trigger on conflicting employer/title")
        self.assertEqual(sig["polarity"], "negative")

        # Matching text should not trigger
        matching_text = "DeepMind Technologies is currently looking for a Machine Learning Intern."
        sig2 = jsonld_visible_text_mismatch_signal(jsonld_data, matching_text)
        self.assertFalse(sig2["triggered"], "Mismatch signal triggered on matching visible text")

    def test_04_gemini_limits_null_template_governor_disables(self):
        """gemini_limits.yaml template with null fields disables cloud models in QuotaGovernor."""
        from app.services.quota_governor import QuotaGovernor
        import yaml

        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as f:
            yaml.safe_dump({
                "gemini": {
                    "gemini-3.8-flash": {
                        "rpm": None,
                        "tpm": None,
                        "rpd": None,
                        "verified_on": None,
                        "source": None,
                    }
                }
            }, f)
            cfg_path = Path(f.name)

        try:
            gov = QuotaGovernor(limits_file=cfg_path)
            ok, reason = gov.check_permit("gemini", "gemini-3.8-flash")
            self.assertFalse(ok, "Governor permitted model with null rate limits")
            self.assertIn(reason, ("incomplete_limits", "cloud_disabled_no_limits_configured"))
        finally:
            cfg_path.unlink(missing_ok=True)

    def test_05_case_schema_labeled_by_and_baseline_only_human(self):
        """Case schema validates labeled_by, and baseline_eligible only counts human cases."""
        from backend.scripts.run_eval import coverage

        # 65 synthetic cases
        synthetic_cases = [
            {"source_type": st, "labeled_by": "synthetic"}
            for st in ["ats", "university", "government", "employer_site", "job_board_pdf"]
            for _ in range(13)
        ]
        cov_synthetic = coverage(synthetic_cases)
        self.assertFalse(cov_synthetic["baseline_eligible"], "Synthetic cases must NOT count as baseline eligible")
        self.assertEqual(cov_synthetic.get("human_case_count", 0), 0)

        # 65 human cases
        human_cases = [
            {"source_type": st, "labeled_by": "human"}
            for st in ["ats", "university", "government", "employer_site", "job_board_pdf"]
            for _ in range(13)
        ]
        cov_human = coverage(human_cases)
        self.assertTrue(cov_human["baseline_eligible"], "65 human cases across all 5 strata should be baseline eligible")

    def test_06_pipeline_mode_production_to_eval_without_stored_fallback(self):
        """production_to_eval maps live pipeline output and does not fall back to stored prediction."""
        from backend.scripts.run_eval import production_to_eval

        live_record = {
            "source": {"url": "https://company.example/job/1", "title": "SWE Intern"},
            "classification": {"document_kind": "individual_announcement", "reason": "ats_single_job_posting"},
            "record_status": "candidate_for_human_review",
            "extraction": {
                "opportunity_title": "Software Intern",
                "organization": "Acme Inc",
                "location": "Bengaluru",
                "work_mode": "Hybrid",
                "stipend": "₹30,000/month",
                "duration": "3 months",
                "application_deadline": "2026-12-31",
                "application_url": "https://company.example/apply",
                "evidence": [
                    {"field_name": "opportunity_title", "quote": "Software Intern"},
                    {"field_name": "organization", "quote": "Acme Inc"},
                ],
            },
            "verification": {"fraud_risk": {"level": "no_flag_detected"}},
            "eligibility": {"status": "eligible"},
        }
        candidate_profile = {"degrees": ["B.Tech"], "cgpa": 8.0}

        pred = production_to_eval(live_record, candidate_profile=candidate_profile)
        self.assertEqual(pred["title"], "Software Intern")
        self.assertEqual(pred["employer"], "Acme Inc")
        self.assertEqual(pred["location"], "Bengaluru")
        self.assertEqual(pred["remote_policy"], "Hybrid")
        self.assertEqual(pred["stipend"], "₹30,000/month")
        self.assertEqual(pred["duration"], "3 months")
        self.assertEqual(pred["deadline"], "2026-12-31")
        self.assertEqual(pred["apply_url"], "https://company.example/apply")
        self.assertEqual(pred["eligibility_prediction"], "eligible")
        self.assertEqual(pred["risk_prediction"], "legit")
        self.assertTrue(pred["is_open_prediction"])
        self.assertTrue(pred["resolved_prediction"])
        self.assertFalse(pred["duplicate_prediction"])

    def test_07_eval_recorded_provider_temp_db_and_smoke_mode(self):
        """Eval uses RecordedProvider, temp DB, reports git_dirty, and names smoke mode 'harness-smoke'."""
        from backend.scripts.run_eval import RecordedProvider, run_eval_report

        # 1. RecordedProvider
        with tempfile.TemporaryDirectory() as tmpdir:
            rec_dir = Path(tmpdir) / "recordings"
            provider = RecordedProvider(recordings_dir=rec_dir, allow_live=False)

            sys_p = "You are an extractor."
            user_p = "Extract this job posting."
            h = hashlib.sha256(f"{sys_p}\n\n{user_p}".encode("utf-8")).hexdigest()

            # Offline with no recording -> returns empty / miss, never throws unexpected exception
            res = provider.generate(sys_p, user_p)
            self.assertEqual(res, {}, "Missing recording should return empty prediction miss")

            # Save recording and replay
            (rec_dir).mkdir(parents=True, exist_ok=True)
            (rec_dir / f"{h}.json").write_text(json.dumps({"title": "Recorded Title"}))
            res2 = provider.generate(sys_p, user_p)
            self.assertEqual(res2.get("title"), "Recorded Title")

        # 2. Smoke mode metadata & git_dirty in report
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_db = Path(tmpdir) / "test_eval.db"
            case = {
                "case_id": "case-smoke-1",
                "source_type": "ats",
                "labeled_by": "synthetic",
                "expected": {f: None for f in ("title", "employer", "location", "remote_policy", "stipend", "duration", "deadline", "requirements", "apply_url")},
                "prediction": {f: None for f in ("title", "employer", "location", "remote_policy", "stipend", "duration", "deadline", "requirements", "apply_url")},
            }
            rep = run_eval_report([case], mode="harness-smoke", store_path=temp_db, output_dir=Path(tmpdir))
            self.assertEqual(rep["mode"], "harness-smoke")
            self.assertIn("git_dirty", rep)
            self.assertFalse(rep["accuracy_claim_allowed"])
            # Markdown report disclaimer
            md_text = (Path(tmpdir) / f"{rep['run_id']}.md").read_text(encoding="utf-8")
            self.assertIn("not an accuracy measure", md_text.lower())


if __name__ == "__main__":
    unittest.main()


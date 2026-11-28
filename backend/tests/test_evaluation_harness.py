import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.services.evaluation_metrics import calculate_metrics, normalize_value
from app.services.opportunity_store import LocalOpportunityStore
from backend.scripts.run_eval import coverage, load_cases, run_replay
from backend.scripts.snapshot_page import capture, sanitized_url, validate_public_url


class EvaluationHarnessTests(unittest.TestCase):
    def test_unicode_whitespace_normalization_is_conservative(self):
        self.assertEqual(normalize_value("  ＡI\u00a0Intern "), "ai intern")
        self.assertEqual(normalize_value("01/02/2026"), "01/02/2026")

    def test_field_and_evidence_metrics_distinguish_false_claims(self):
        metrics = calculate_metrics([{
            "expected": {"title": "AI Intern", "stipend": None},
            "prediction": {"title": "AI Intern", "stipend": "₹10,000"},
            "snapshot_text": "AI Intern, 10 weeks",
            "evidence": {"title": "AI Intern", "stipend": "₹10,000"},
        }])
        self.assertEqual(metrics["field_metrics"]["title"]["f1"], 1.0)
        self.assertEqual(metrics["field_metrics"]["stipend"]["fp"], 1)
        self.assertEqual(metrics["evidence"]["evidence_support_rate"], 0.5)

    def test_coverage_requires_sixty_human_cases_and_all_source_strata(self):
        cases = [{"source_type": item} for item in ["ats", "university", "government", "employer_site", "job_board_pdf"]]
        result = coverage(cases)
        self.assertFalse(result["baseline_eligible"])
        self.assertEqual(result["case_count"], 5)

    def test_gold_schema_is_not_loaded_as_a_labeled_case(self):
        with tempfile.TemporaryDirectory() as temp:
            schema = ROOT / "models" / "evaluations" / "gold" / "case.schema.json"
            Path(temp, "case.schema.json").write_bytes(schema.read_bytes())
            self.assertEqual(load_cases(temp), [])

    def test_replay_is_deterministic_and_persists_eval_runs_additively(self):
        case = {
            "case_id": "maintainer-labeled-1", "source_type": "ats",
            "expected": {field: None for field in ("title", "employer", "location", "remote_policy",
                         "stipend", "duration", "deadline", "requirements", "apply_url")},
            "prediction": {},
        }
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            db = root / "eval.sqlite3"
            first = run_replay([case], timestamp="2026-01-01T00:00:00+00:00", run_id="replay-1",
                               sha="abc", output_dir=root / "out", store_path=db)
            second = run_replay([case], timestamp="2026-01-01T00:00:00+00:00", run_id="replay-2",
                                sha="abc", output_dir=root / "out", store_path=db)
            self.assertEqual(first["metrics"], second["metrics"])
            store = LocalOpportunityStore(db)
            with store._connect() as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM eval_runs").fetchone()[0], 2)
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 8)
                self.assertEqual(
                    [row[0] for row in connection.execute(
                        "SELECT version FROM schema_migrations ORDER BY version"
                    )], [1, 2, 3, 4, 5, 6, 7, 8],
                )

    def test_snapshot_capture_requires_explicit_network_opt_in(self):
        with self.assertRaises(PermissionError):
            capture("https://example.org/job", "case", allow_network=False)
        with self.assertRaisesRegex(PermissionError, "Review source terms"):
            capture("https://example.org/job", "case", allow_network=True)

    def test_snapshot_url_removes_tracking_parameters(self):
        from urllib.parse import urlsplit
        parsed = urlsplit("https://example.org/job?utm_source=search&ref=portal#section")
        self.assertEqual(sanitized_url(parsed), "https://example.org/job?ref=portal")

    def test_all_cases_load_and_baseline_eligibility_gates_synthetic(self):
        cases = load_cases()
        self.assertGreaterEqual(len(cases), 60)
        cov = coverage(cases)
        # Synthetic cases must not be certified as baseline eligible
        self.assertFalse(cov["baseline_eligible"])
        self.assertEqual(len(cov["missing_source_types"]), 0)
        self.assertEqual(set(cov["source_types"]), {"ats", "university", "government", "employer_site", "job_board_pdf"})

        # If labeled_by is human, 60+ cases across all 5 strata are baseline eligible
        human_cases = [dict(c, labeled_by="human") for c in cases]
        cov_human = coverage(human_cases)
        self.assertTrue(cov_human["baseline_eligible"])


if __name__ == "__main__":
    unittest.main()

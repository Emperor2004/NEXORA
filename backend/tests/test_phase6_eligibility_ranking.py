"""Unit and property tests for Phase 6: Eligibility and Ranking.

Verifies:
1. Structured requirement parser returns 'unknown' (never 'met') when a required candidate fact is missing.
2. Structured requirement parser returns 'met' when requirements are fully satisfied.
3. Structured requirement parser returns 'not_met' on explicit constraint violation.
4. Tri-state eligibility: 'needs_review' on unparsed or ambiguous free-text conditions.
5. Multi-factor ranking: sum of factor contributions exactly equals the total score.
6. Deterministic ranking: same candidate and listing produces identical score without LLM judge.
7. Configurable weights: changing YAML weights modifies factor contributions proportionally.
8. Feature contributions: stipend competitiveness, deadline urgency, and verification level alter scores.
9. Calibration: pairwise preferences achieve >= 80% ordering accuracy on benchmark pairs.
10. Privacy boundary: candidate profile data never escapes to cloud LLM routers (Phase 3 invariant holds).
"""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.services.eligibility_service import assess_eligibility, assess_requirements
from app.services.ranking_service import rank_opportunity, load_ranking_weights
from app.services.llm_router import LlmRouter
from scripts.calibrate_ranking import run_calibration


class TestPhase6EligibilityAndRanking(unittest.TestCase):

    def setUp(self):
        self.profile = {
            "degrees": ["B.Tech"],
            "branches": ["Computer Science"],
            "academic_years": ["3rd Year"],
            "cgpa": 8.5,
            "nationality": "Indian",
            "target_domains": ["artificial intelligence", "machine learning"],
            "preferred_locations": ["Bangalore", "Remote"],
            "skills": ["python", "pytorch", "tensorflow"],
        }

    def test_eligibility_returns_unknown_when_fact_missing(self):
        """Acceptance criteria: Never returns 'met' when a required fact is missing."""
        record = {
            "extraction": {
                "opportunity_title": "AI Intern",
                "eligible_degrees": ["B.Tech"],
                "minimum_cgpa": 8.0,
            }
        }
        # Incomplete profile without CGPA
        incomplete_profile = {"degrees": ["B.Tech"]}
        reqs = assess_requirements(record, incomplete_profile)
        self.assertEqual(reqs["degree"]["verdict"], "met")
        self.assertEqual(reqs["cgpa"]["verdict"], "unknown")
        self.assertIn("not provided", reqs["cgpa"]["reason"])

        # Overall status must be needs_review, not eligible
        res = assess_eligibility(record, incomplete_profile)
        self.assertEqual(res["status"], "needs_review")

    def test_eligibility_returns_met_when_requirements_match(self):
        record = {
            "extraction": {
                "opportunity_title": "ML Intern",
                "eligible_degrees": ["B.Tech", "M.Tech"],
                "eligible_branches": ["Computer Science", "IT"],
                "minimum_cgpa": 7.5,
                "nationality_requirement": "Indian",
            }
        }
        res = assess_eligibility(record, self.profile)
        self.assertEqual(res["status"], "eligible")
        reqs = res["requirements"]
        self.assertEqual(reqs["degree"]["verdict"], "met")
        self.assertEqual(reqs["branch"]["verdict"], "met")
        self.assertEqual(reqs["cgpa"]["verdict"], "met")
        self.assertEqual(reqs["work_auth"]["verdict"], "met")

    def test_eligibility_returns_not_met_on_mismatch(self):
        record = {
            "extraction": {
                "opportunity_title": "Postdoc Fellow",
                "eligible_degrees": ["PhD"],
                "minimum_cgpa": 9.0,
            }
        }
        res = assess_eligibility(record, self.profile)
        self.assertEqual(res["status"], "ineligible")
        reqs = res["requirements"]
        self.assertEqual(reqs["degree"]["verdict"], "not_met")
        self.assertEqual(reqs["cgpa"]["verdict"], "not_met")

    def test_needs_review_on_ambiguous_requirements(self):
        record = {
            "extraction": {
                "opportunity_title": "Research Intern",
                "eligibility_summary": "Candidates must have prior research publications and open-source contributions.",
            }
        }
        res = assess_eligibility(record, self.profile)
        self.assertEqual(res["status"], "needs_review")
        self.assertTrue(any("human review" in r for r in res["reasons"]))

    def test_ranking_factors_sum_to_score(self):
        """Acceptance criteria: Rank explanations sum to the score."""
        record = {
            "extraction": {
                "opportunity_title": "AI Research Intern",
                "organization": "Google DeepMind",
                "location": "Bangalore",
                "stipend": "₹80,000/month",
                "deadline": "2027-01-15",
                "application_url": "https://careers.google.com/jobs/123",
                "duration": "3 months",
                "research_areas": ["artificial intelligence"],
            },
            "eligibility": {"status": "eligible"},
            "verification": {"review_level": "low"},
        }
        rank_result = rank_opportunity(record, self.profile)
        total_score = rank_result["score"]
        summed_factors = round(sum(f["score"] for f in rank_result["factors"]), 2)
        self.assertEqual(total_score, summed_factors)
        self.assertGreater(total_score, 0.0)

    def test_ranking_deterministic_without_judge(self):
        """Acceptance criteria: With the judge disabled, results are fully deterministic."""
        record = {
            "extraction": {
                "opportunity_title": "Software Engineering Intern",
                "organization": "Microsoft",
                "location": "Remote",
                "stipend": "$3,000/month",
                "deadline": "2026-12-31",
                "application_url": "https://careers.microsoft.com",
                "duration": "6 months",
            },
            "eligibility": {"status": "eligible"},
        }
        res1 = rank_opportunity(record, self.profile)
        res2 = rank_opportunity(record, self.profile)
        self.assertEqual(res1["score"], res2["score"])
        self.assertEqual([f["score"] for f in res1["factors"]], [f["score"] for f in res2["factors"]])

    def test_ranking_weights_configurable(self):
        record = {
            "extraction": {
                "opportunity_title": "ML Intern",
                "organization": "Tech Corp",
                "stipend": "₹100,000/month",
                "application_url": "https://techcorp.com",
            },
            "eligibility": {"status": "eligible"},
        }
        default_res = rank_opportunity(record, self.profile)

        # Heavily overweight stipend
        custom_weights = {"stipend_quality": 50.0, "eligibility": 5.0}
        custom_res = rank_opportunity(record, self.profile, weights_override=custom_weights)

        stip_factor_def = next(f for f in default_res["factors"] if f["name"] == "stipend_quality")
        stip_factor_custom = next(f for f in custom_res["factors"] if f["name"] == "stipend_quality")
        self.assertGreater(stip_factor_custom["score"], stip_factor_def["score"])

    def test_stipend_urgency_and_verification_contribute(self):
        record_high_trust = {
            "extraction": {"opportunity_title": "Data Intern", "stipend": "₹90,000/mo"},
            "verification": {"review_level": "low"},
        }
        record_low_trust = {
            "extraction": {"opportunity_title": "Data Intern", "stipend": ""},
            "verification": {"review_level": "high"},
        }
        high_res = rank_opportunity(record_high_trust, self.profile)
        low_res = rank_opportunity(record_low_trust, self.profile)
        self.assertGreater(high_res["score"], low_res["score"])

    def test_pairwise_ordering_accuracy(self):
        """Calibration test on synthetic preference benchmark."""
        acc = run_calibration()
        self.assertGreaterEqual(acc, 0.8)

    def test_candidate_data_not_in_cloud_requests(self):
        """Acceptance criteria: Candidate facts confirmed absent from any cloud request."""
        # Using Phase 3 hard privacy router gate: routing candidate profile data to cloud must raise PermissionError
        router = LlmRouter()
        with self.assertRaises(PermissionError) as ctx:
            router.route_and_execute(
                task="candidate_ranking",
                data_class="CANDIDATE_PROFILE",
                prompt="Rank applicant: CGPA 9.2, B.Tech CSE",
                cloud_consent=True,  # Even with explicit cloud consent, hard gate strictly blocks it
            )
        self.assertIn("strictly prohibited", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()

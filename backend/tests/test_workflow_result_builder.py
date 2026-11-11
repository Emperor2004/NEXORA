import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.services.workflow_result_builder import build_workflow_result


class WorkflowResultBuilderTests(unittest.TestCase):
    def test_verifies_persists_sorts_and_summarizes_records(self):
        primary = {
            "extraction": {"organization": "Acme", "opportunity_title": "Research intern"},
            "source": {"url": "https://jobs.example/primary"},
            "source_records": [{"url": "https://board.example/primary", "adapter": "indeed"}],
            "verification": {"fraud_risk": {"level": "elevated_review", "signals": [{"quote": "pay a fee"}]}},
            "eligibility": {"status": "needs_review"},
            "ranking": {"score": 34},
        }
        stronger = {
            "extraction": {"organization": "Acme", "opportunity_title": "Research assistant"},
            "source": {"url": "https://careers.acme.example/role"},
            "verification": {},
            "eligibility": {"status": "eligible"},
            "ranking": {"score": 91},
        }
        programme = {"extraction": {"document_kind": "programme_information"}, "source": {"url": "https://uni.example/program"}}
        store = Mock()
        store.save_opportunity.side_effect = ["saved-primary", "saved-stronger"]
        processor = SimpleNamespace(
            output_records=[primary, programme, stronger],
            store=store,
            retrieved_documents=[{"requested_url": "https://jobs.example/primary"}],
            attempted_documents=3,
            listing_match_review=[{"status": "no_exact_match"}],
            errors=[{"stage": "fetch", "url": "https://bad.example"}],
            agent_runs=[{"agent_name": "discovery_planner"}],
        )

        def verified(record, corroborating_sources):
            return {
                "verification_status": "not_independently_verified",
                "verification_reason": "no second matching source",
                "fraud_risk": {"level": "unknown", "signals": []},
                "independent_sources": corroborating_sources,
            }

        with patch("app.services.workflow_result_builder.assess_verification", side_effect=verified) as assess:
            result = build_workflow_result(
                {"keywords": ["research"]},
                [{"adapter": "government"}, {"adapter": "university"}],
                {"results": [{"url": "https://jobs.example/primary"}], "total_unique_results": 8},
                processor,
            )

        self.assertEqual([item["ranking"]["score"] for item in result["opportunities"]], [91, 34])
        self.assertEqual(result["opportunities"][0]["opportunity_id"], "saved-stronger")
        self.assertEqual(primary["verification"]["fraud_risk"]["level"], "elevated_review")
        self.assertEqual(result["summary"]["sources_discovered"], 8)
        self.assertEqual(result["summary"]["source_adapters_queried"], ["government", "university"])
        self.assertEqual(result["summary"]["records_needing_review"], 1)
        self.assertEqual(result["summary"]["non_individual_records"], 1)
        self.assertEqual(result["non_individual_sources"], [programme])
        self.assertNotIn("results", result["search"])
        self.assertEqual(store.save_opportunity.call_count, 2)
        self.assertEqual(assess.call_count, 2)
        second_corrob = assess.call_args_list[1].kwargs["corroborating_sources"]
        self.assertIn("https://board.example/primary", [item["url"] for item in second_corrob])

    def test_empty_result_set_is_valid_and_keeps_diagnostics(self):
        processor = SimpleNamespace(
            output_records=[], store=Mock(), retrieved_documents=[], attempted_documents=0,
            listing_match_review=[], errors=[{"stage": "search", "error": "offline"}],
            agent_runs=[{"agent_name": "discovery_planner"}],
        )

        result = build_workflow_result({}, [], {"results": [], "total_unique_results": 0}, processor)

        self.assertEqual(result["opportunities"], [])
        self.assertEqual(result["summary"]["failures"], 1)
        self.assertEqual(result["errors"], processor.errors)
        processor.store.save_opportunity.assert_not_called()


if __name__ == "__main__":
    unittest.main()

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.services.workflow_document_processor import WorkflowDocumentProcessor


def extracted_record():
    return {
        "source": {},
        "extraction": {
            "document_kind": "individual_announcement",
            "opportunity_title": "Research Intern",
            "organization": "Example Institute",
            "location": "Remote",
            "evidence": [],
        },
    }


def agent_result(record=None, status="succeeded"):
    return SimpleNamespace(
        status=status,
        structured_output=record if record is not None else extracted_record(),
        model_dump=lambda **_: {"agent_name": "opportunity_extractor", "status": status},
    )


class WorkflowDocumentProcessorTests(unittest.TestCase):
    def setUp(self):
        self.store = Mock()
        self.store.save_opportunity.side_effect = ["opportunity-1", "opportunity-1"]
        self.processor = WorkflowDocumentProcessor(
            workflow_id="workflow-test",
            candidate_profile={"degrees": ["BSc"]},
            max_results=3,
            parent_task_id="supervisor-task",
            store=self.store,
        )
        self.document = {
            "final_url": "https://careers.example/intern",
            "fetch_status": "fetched",
            "extraction_status": "extracted",
            "extracted_text": "Research internship announcement.",
        }

    def _patch_successful_agent(self, run_task=None):
        stack = patch("app.services.workflow_document_processor.extract_document", return_value=self.document)
        stack.start()
        self.addCleanup(stack.stop)
        stack = patch("app.services.workflow_document_processor.get_agent_profile", return_value=SimpleNamespace(timeout_seconds=20, max_output_tokens=700, allowed_providers=["ollama"]))
        stack.start()
        self.addCleanup(stack.stop)
        stack = patch("app.services.workflow_document_processor.create_agent_task", return_value="extract-task")
        stack.start()
        self.addCleanup(stack.stop)
        stack = patch("app.services.workflow_document_processor.run_agent_task", side_effect=run_task or (lambda *_: agent_result()))
        run_mock = stack.start()
        self.addCleanup(stack.stop)
        stack = patch("app.services.workflow_document_processor.assess_verification", return_value={"verification_status": "not_independently_verified", "fraud_risk": {"level": "unknown"}})
        stack.start()
        self.addCleanup(stack.stop)
        stack = patch("app.services.workflow_document_processor.assess_eligibility", return_value={"status": "needs_review"})
        stack.start()
        self.addCleanup(stack.stop)
        stack = patch("app.services.workflow_document_processor.rank_opportunity", return_value={"score": 42})
        stack.start()
        self.addCleanup(stack.stop)
        return run_mock

    def test_success_preserves_provenance_and_runs_assessment(self):
        self._patch_successful_agent()

        accepted = self.processor.process(
            "https://careers.example/intern",
            "Research Intern",
            "company_career_page",
            candidate_metadata={"candidate_title": "Research Intern"},
            discovery_result={"source_adapter": "company_careers", "title": "Search title"},
        )

        self.assertTrue(accepted)
        self.assertEqual(self.processor.attempted_documents, 1)
        self.assertEqual(self.processor.output_records[0]["opportunity_id"], "opportunity-1")
        self.assertEqual(self.processor.output_records[0]["source"]["original_source_url"], "https://careers.example/intern")
        self.assertEqual(self.processor.output_records[0]["source"]["discovery_source"]["adapter"], "company_careers")
        self.assertEqual(self.processor.output_records[0]["eligibility"]["status"], "needs_review")
        self.assertEqual(self.processor.agent_runs[0]["status"], "succeeded")
        self.store.save_opportunity.assert_called_once()

    def test_failed_fetch_is_recorded_without_running_extraction(self):
        with patch("app.services.workflow_document_processor.extract_document", return_value={
            "fetch_status": "blocked", "extraction_status": "fetch_failed", "error": "robots denied",
        }), patch("app.services.workflow_document_processor.run_agent_task") as run_task:
            accepted = self.processor.process("https://example.org/closed", "Old post", "web")

        self.assertFalse(accepted)
        self.assertEqual(self.processor.errors[0]["stage"], "fetch_or_text_extraction")
        self.assertEqual(self.processor.errors[0]["error"], "robots denied")
        run_task.assert_not_called()
        self.store.save_opportunity.assert_not_called()

    def test_individual_record_without_title_or_organization_is_rejected(self):
        invalid = extracted_record()
        invalid["extraction"]["opportunity_title"] = None
        self._patch_successful_agent(run_task=lambda *_: agent_result(invalid))

        accepted = self.processor.process("https://careers.example/intern", "Intern", "company")

        self.assertFalse(accepted)
        self.assertEqual(self.processor.errors[0]["stage"], "extraction_validation")
        self.assertEqual(self.processor.output_records[0]["record_status"], "needs_human_review")
        self.store.save_opportunity.assert_not_called()

    def test_non_vacancy_pages_do_not_exhaust_requested_opportunity_limit(self):
        self.processor.attempted_documents = self.processor.max_results

        self.assertTrue(self.processor.has_capacity())

    def test_duplicate_vacancy_adds_source_provenance_instead_of_second_record(self):
        self._patch_successful_agent()
        first_url = "https://careers.example/intern"
        second_url = "https://jobs.example/posting/2"
        self.processor.process(first_url, "Research Intern", "company", discovery_result={"source_adapter": "company_careers"})
        self.processor.process(second_url, "Research Intern", "job_board", discovery_result={"source_adapter": "indeed"})

        self.assertEqual(len(self.processor.output_records), 1)
        self.assertEqual(self.processor.output_records[0]["source_records"], [{"url": second_url, "adapter": "indeed"}])
        self.assertEqual(self.store.save_opportunity.call_count, 2)

    def test_result_cap_prevents_an_extra_fetch(self):
        self.processor.max_results = 1
        self._patch_successful_agent()
        self.processor.process("https://careers.example/one", "Intern", "company")
        with patch("app.services.workflow_document_processor.extract_document") as fetch:
            accepted = self.processor.process("https://careers.example/two", "Intern 2", "company")

        self.assertFalse(accepted)
        fetch.assert_not_called()
        self.assertEqual(self.processor.attempted_documents, 1)


if __name__ == "__main__":
    unittest.main()

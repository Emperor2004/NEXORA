import unittest
from unittest.mock import patch

from app.services.internship_workflow_service import InternshipWorkflow


class WorkflowFacadeTests(unittest.TestCase):
    def test_rejects_out_of_range_result_limit_before_planning(self):
        workflow = InternshipWorkflow(store=object())
        with patch("app.services.internship_workflow_service.plan_discovery") as plan:
            with self.assertRaisesRegex(ValueError, "between 1 and 10"):
                workflow.run("Find internships", max_results=11)
        plan.assert_not_called()

    @patch("app.services.internship_workflow_service.build_workflow_result")
    @patch("app.services.internship_workflow_service.resolve_search_results")
    @patch("app.services.internship_workflow_service.WorkflowDocumentProcessor")
    @patch("app.services.internship_workflow_service.search_internships")
    @patch("app.services.internship_workflow_service.plan_discovery")
    def test_coordinates_modules_and_returns_the_result_builder_output(
        self, plan, search, processor_class, resolve, build_result
    ):
        plan.return_value = ({"keywords": ["research"]}, [{"adapter": "university"}], ["search query"], {"status": "succeeded"})
        search_report = {"results": [{"url": "https://example.org/posting"}]}
        search.return_value = search_report
        processor = processor_class.return_value
        processor.agent_runs = []
        expected = {"opportunities": [], "summary": {"failures": 0}}
        build_result.return_value = expected
        store = object()
        workflow = InternshipWorkflow(store=store)

        actual = workflow.run(
            "Find research internships", candidate_profile={"degrees": ["BSc"]},
            max_results=4, workflow_id="workflow-id", parent_task_id="supervisor-task",
        )

        self.assertIs(actual, expected)
        plan.assert_called_once_with(
            "Find research internships", "workflow-id", "supervisor-task",
            allow_cloud_processing=False,
        )
        search.assert_called_once_with(queries=["search query"], max_results_per_query=3)
        processor_class.assert_called_once_with(
            workflow_id="workflow-id", candidate_profile={"degrees": ["BSc"]},
            max_results=4, parent_task_id="supervisor-task", store=store,
        )
        self.assertEqual(processor.agent_runs, [{"status": "succeeded"}])
        resolve.assert_called_once_with(search_report["results"], processor)
        build_result.assert_called_once_with(
            {"keywords": ["research"]}, [{"adapter": "university"}], search_report, processor
        )


if __name__ == "__main__":
    unittest.main()

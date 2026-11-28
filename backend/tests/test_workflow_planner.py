import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.services import workflow_planner


class WorkflowPlannerTests(unittest.TestCase):
    @patch("app.services.workflow_planner.build_source_queries")
    @patch("app.services.workflow_planner.run_agent_task")
    @patch("app.services.workflow_planner.create_agent_task")
    @patch("app.services.workflow_planner.get_agent_profile")
    def test_combines_planner_and_source_queries_with_a_hard_limit(
        self, get_profile, create_task, run_task, build_sources
    ):
        profile = SimpleNamespace(timeout_seconds=60, max_output_tokens=900, allowed_providers=["ollama"])
        get_profile.return_value = profile
        task = object()
        create_task.return_value = task
        plan = {"search_queries": [f"planner query {n}" for n in range(8)], "keywords": ["research"]}
        run_task.return_value = SimpleNamespace(
            status="succeeded",
            structured_output=plan,
            model_dump=lambda **_: {"agent_name": "discovery_planner", "status": "succeeded"},
        )
        source_queries = [{"adapter": f"source-{n}", "query": f"source query {n}"} for n in range(20)]
        build_sources.return_value = source_queries

        result_plan, result_sources, queries, run = workflow_planner.plan_discovery(
            "summer research internship", "workflow-1", "parent-1",
            allow_cloud_processing=True,
        )

        self.assertEqual(result_plan, plan)
        self.assertEqual(result_sources, source_queries)
        self.assertEqual(len(queries), workflow_planner.MAX_SEARCH_QUERIES)
        self.assertEqual(
            [item["query"] for item in queries[:4]],
            plan["search_queries"][:4],
        )
        self.assertEqual(queries[0]["search_type"], "text")
        self.assertEqual(queries[0]["adapter"], "planner")
        self.assertEqual(run["agent_name"], "discovery_planner")
        create_task.assert_called_once_with(
            "discovery_planner", "workflow-1", {
                "user_request": "summer research internship",
                "allow_cloud_processing": True,
            },
            parent_task_id="parent-1", privacy_classification="user_provided",
            allow_cloud_processing=True,
        )
        build_sources.assert_called_once_with("summer research internship research")

    @patch("app.services.workflow_planner.build_source_queries", return_value=[])
    @patch("app.services.workflow_planner.run_agent_task")
    @patch("app.services.workflow_planner.create_agent_task")
    @patch("app.services.workflow_planner.get_agent_profile")
    def test_rejects_failed_planner_task(self, get_profile, create_task, run_task, _sources):
        get_profile.return_value = SimpleNamespace()
        create_task.return_value = object()
        run_task.return_value = SimpleNamespace(status="terminal_failure")

        with self.assertRaisesRegex(RuntimeError, "planning agent"):
            workflow_planner.plan_discovery("internship search", "workflow-2")

    @patch("app.services.workflow_planner.build_source_queries", return_value=[])
    @patch("app.services.workflow_planner.run_agent_task")
    @patch("app.services.workflow_planner.create_agent_task")
    @patch("app.services.workflow_planner.get_agent_profile")
    def test_rejects_empty_plan_queries(self, get_profile, create_task, run_task, _sources):
        get_profile.return_value = SimpleNamespace()
        create_task.return_value = object()
        run_task.return_value = SimpleNamespace(
            status="succeeded", structured_output={"search_queries": [], "keywords": []},
            model_dump=lambda **_: {},
        )

        with self.assertRaisesRegex(ValueError, "did not produce"):
            workflow_planner.plan_discovery("internship search", "workflow-3")


if __name__ == "__main__":
    unittest.main()

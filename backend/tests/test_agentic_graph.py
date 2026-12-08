"""Tests for the multi-node cyclic agentic LangGraph workflow."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.graph.workflow import run_supervised_workflow


class AgenticGraphTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmpdir.name) / "test_agentic.sqlite3")
        self.env_patch = patch.dict(
            os.environ,
            {"NEXORA_DB_PATH": self.db_path},
            clear=False,
        )
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()
        self.tmpdir.cleanup()

    def test_cyclic_agentic_graph_reformulates_and_terminates_on_target(self):
        call_count = {"search": 0}

        def fake_plan(user_request, workflow_id, parent_task_id, allow_cloud_processing=False):
            return (
                {"keywords": ["machine learning", "intern"], "locations": ["India"]},
                [{"adapter": "web", "query": "machine learning intern India"}],
                ["machine learning intern India"],
                {"agent": "discovery_planner", "status": "succeeded"},
            )

        def fake_search(queries, max_results_per_query=3):
            call_count["search"] += 1
            idx = call_count["search"]
            return {
                "queries_executed": len(queries),
                "successful_queries": len(queries),
                "empty_queries": 0,
                "failed_queries": 0,
                "results": [
                    {
                        "url": f"https://example.org/job-{idx}",
                        "title": f"ML Intern {idx}",
                        "snippet": "Apply for ML intern",
                        "adapter": "web",
                    }
                ],
                "total_unique_results": 1,
                "search_types_used": ["text"],
                "query_categories_used": ["general"],
                "source_adapters_found": {"web": 1},
            }

        def fake_resolve(results, processor):
            for item in results:
                processor.output_records.append({
                    "opportunity_id": f"opp-{len(processor.output_records) + 1}-{item['url'][-1]}",
                    "extraction": {
                        "opportunity_title": item["title"],
                        "organization": "Example Lab",
                        "location": "Remote",
                    },
                    "source": {"url": item["url"], "adapter": "web"},
                    "verification": {"verification_status": "not_independently_verified"},
                    "eligibility": {"status": "needs_review"},
                    "ranking": {"score": 75.0},
                })

        def fake_build(plan, source_queries, search_report, processor):
            return {
                "opportunities": processor.output_records,
                "summary": {
                    "sources_discovered": search_report.get("total_unique_results", 0),
                    "individual_opportunities_extracted": len(processor.output_records),
                    "failures": 0,
                },
                "search": search_report,
                "agent_runs": processor.agent_runs,
            }

        with (
            patch("app.graph.agentic_nodes.plan_discovery", side_effect=fake_plan),
            patch("app.graph.agentic_nodes.search_internships", side_effect=fake_search),
            patch("app.graph.agentic_nodes.resolve_search_results", side_effect=fake_resolve),
            patch("app.graph.agentic_nodes.build_workflow_result", side_effect=fake_build),
        ):
            result = run_supervised_workflow(
                user_request="Find machine learning internships in India",
                max_results=2,
            )

        self.assertEqual(call_count["search"], 2)
        self.assertEqual(len(result["opportunities"]), 2)
        self.assertEqual(result["agentic_loop"]["rounds_executed"], 2)
        self.assertEqual(result["agentic_loop"]["stop_reason"], "target_vacancies_reached")
        self.assertGreater(result["agentic_loop"]["queries_issued"], 1)

        collab = result["peer_collaboration"]
        self.assertGreaterEqual(collab["total_messages"], 6)
        self.assertEqual(collab["acknowledged_messages"], collab["total_messages"])
        self.assertIn("discovery_planner", collab["participating_agents"])
        self.assertIn("multi_source_discovery", collab["participating_agents"])
        self.assertIn("source_resolution", collab["participating_agents"])
        self.assertIn("ranking_recommendation", collab["participating_agents"])
        self.assertIn("workflow_supervisor", collab["participating_agents"])

    def test_peer_critique_triggers_reformulation_with_hints(self):
        seen_queries_per_round = []

        def fake_plan(user_request, workflow_id, parent_task_id, allow_cloud_processing=False):
            return (
                {"keywords": ["robotics", "intern"], "locations": ["Remote"]},
                [{"adapter": "web", "query": "robotics intern"}],
                ["robotics intern"],
                {"agent": "discovery_planner", "status": "succeeded"},
            )

        def fake_search(queries, max_results_per_query=3):
            seen_queries_per_round.append(list(queries))
            idx = len(seen_queries_per_round)
            return {
                "queries_executed": len(queries),
                "successful_queries": len(queries),
                "empty_queries": 0,
                "failed_queries": 0,
                "results": [
                    {
                        "url": f"https://example.org/robotics-{idx}",
                        "title": f"Robotics Intern {idx}",
                        "snippet": "Apply",
                        "adapter": "web",
                    }
                ],
                "total_unique_results": idx,
                "search_types_used": ["text"],
                "query_categories_used": ["general"],
                "source_adapters_found": {"web": idx},
            }

        def fake_resolve(results, processor):
            for item in results:
                is_first = item["url"].endswith("-1")
                processor.output_records.append({
                    "opportunity_id": f"opp-{item['url'][-1]}",
                    "extraction": {"opportunity_title": item["title"], "organization": "Lab"},
                    "source": {"url": item["url"], "adapter": "web"},
                    "verification": {
                        "fraud_risk": {"level": "elevated_review" if is_first else "low"}
                    },
                    "eligibility": {"status": "met"},
                    "ranking": {"score": 80.0},
                })

        def fake_build(plan, source_queries, search_report, processor):
            return {
                "opportunities": processor.output_records,
                "summary": {
                    "sources_discovered": search_report.get("total_unique_results", 0),
                    "individual_opportunities_extracted": len(processor.output_records),
                    "failures": 0,
                },
                "search": search_report,
                "agent_runs": processor.agent_runs,
            }

        with (
            patch("app.graph.agentic_nodes.plan_discovery", side_effect=fake_plan),
            patch("app.graph.agentic_nodes.search_internships", side_effect=fake_search),
            patch("app.graph.agentic_nodes.resolve_search_results", side_effect=fake_resolve),
            patch("app.graph.agentic_nodes.build_workflow_result", side_effect=fake_build),
        ):
            result = run_supervised_workflow(
                user_request="Find robotics internships remote",
                max_results=2,
            )

        self.assertEqual(len(seen_queries_per_round), 2)
        self.assertIn("official careers", " ".join(seen_queries_per_round[1]))
        collab = result["peer_collaboration"]
        self.assertGreaterEqual(collab["by_type"].get("request_refinement", 0), 1)
        self.assertIn("verification_fraud_risk", collab["participating_agents"])


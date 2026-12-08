"""Multi-difficulty (Easy, Medium, Hard) simulations across all 12 NEXORA agents."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.agents.application_preparation_agent import ApplicationPreparationAgent
from app.agents.application_tracking_agent import ApplicationTrackingAgent
from app.agents.registry import AGENT_PROFILES, get_agent_profile
from app.graph.application_workflow import run_application_preparation
from app.graph.workflow import run_supervised_workflow
from app.services.agent_bus import post_peer_message, summarize_peer_collaboration


class _InMemoryAppStore:
    """Minimal in-memory store for ApplicationTrackingAgent & ApplicationPreparationAgent simulations."""

    def __init__(self):
        self.apps = {
            "app-easy-1": {"application_id": "app-easy-1", "status": "prepared", "opportunity_id": "opp-easy-1"},
            "app-med-1": {"application_id": "app-med-1", "status": "draft", "opportunity_id": "opp-med-1"},
        }
        self.preparations = {
            "app-easy-1": {"revision_digest": "sha256:easy1", "status": "prepared"},
        }
        self.submissions = {
            "app-easy-1": [],
        }

    def get_application(self, application_id):
        return self.apps.get(application_id)

    def latest_preparation(self, application_id):
        return self.preparations.get(application_id)

    def list_submission_attempts(self, application_id):
        return list(self.submissions.get(application_id, []))


class AgentDifficultySimulations(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmpdir.name) / "test_simulations.sqlite3")
        self.env_patch = patch.dict(os.environ, {"NEXORA_DB_PATH": self.db_path}, clear=False)
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()
        self.tmpdir.cleanup()

    def test_easy_simulation_all_12_agents_clean_single_round(self):
        """EASY: Clean inputs, 1-round discovery, full extraction/verification/prep/tracking."""
        def fake_plan(user_request, workflow_id, parent_task_id, allow_cloud_processing=False):
            return (
                {"keywords": ["python", "backend", "intern"], "locations": ["Remote"]},
                [{"adapter": "greenhouse", "query": "python backend intern"}],
                ["python backend intern"],
                {"agent_name": "discovery_planner", "status": "succeeded"},
            )

        def fake_search(queries, max_results_per_query=3):
            return {
                "queries_executed": len(queries),
                "successful_queries": len(queries),
                "empty_queries": 0,
                "failed_queries": 0,
                "results": [
                    {
                        "url": "https://boards.greenhouse.io/acme/jobs/101",
                        "title": "Python Backend Intern",
                        "snippet": "Remote Python internship",
                        "adapter": "greenhouse",
                    }
                ],
                "total_unique_results": 1,
                "search_types_used": ["ats"],
                "query_categories_used": ["ats_board"],
                "source_adapters_found": {"greenhouse": 1},
            }

        def fake_resolve(results, processor):
            for idx, item in enumerate(results, start=1):
                processor.retrieved_documents.append({"url": item["url"], "status": "fetched"})
                processor.output_records.append({
                    "opportunity_id": f"opp-easy-{idx}",
                    "extraction": {
                        "opportunity_title": "Python Backend Intern",
                        "organization": "Acme Corp",
                        "location": "Remote",
                    },
                    "evidence_validation": {
                        "field_validation": {
                            "opportunity_title": {"status": "supported_by_source_quote"},
                            "organization": {"status": "supported_by_source_quote"},
                        }
                    },
                    "source": {"url": item["url"], "adapter": "greenhouse"},
                    "verification": {"fraud_risk": {"level": "low"}, "verification_status": "corroborated"},
                    "eligibility": {"status": "met"},
                    "ranking": {"score": 92.0},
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
                user_request="Find remote Python backend internships",
                candidate_profile={"degree": "B.Tech CSE", "skills": ["Python", "FastAPI"]},
                max_results=1,
            )

        self.assertEqual(result["workflow_status"], "succeeded")
        self.assertEqual(result["agentic_loop"]["rounds_executed"], 1)
        self.assertEqual(result["agentic_loop"]["stop_reason"], "target_vacancies_reached")
        self.assertEqual(result["peer_collaboration"]["by_type"].get("request_refinement", 0), 0)

        # Exercise candidate_profile, document_retrieval, opportunity_extractor, application_preparation, application_tracking
        for required in ("candidate_profile", "document_retrieval", "opportunity_extractor"):
            self.assertIn(required, AGENT_PROFILES)

        prep_agent = ApplicationPreparationAgent()
        prepared = prep_agent.prepare(
            application={"application_id": "app-easy-1"},
            opportunity=result["opportunities"][0],
            candidate_facts=[
                {"fact_key": "full_name", "value": "Asha Rao", "verification_status": "user_confirmed"},
                {"fact_key": "skills", "value": ["Python", "FastAPI"], "verification_status": "user_confirmed"},
            ],
            questions=[{"field_id": "q1", "label": "Primary skills", "candidate_fact_key": "skills"}],
        )
        self.assertIn("Python Backend Intern", prepared["documents"]["resume"]["content"])
        self.assertEqual(prepared["documents"]["answers"][0]["answer"], "Python, FastAPI")

        store = _InMemoryAppStore()
        tracker = ApplicationTrackingAgent(store)
        tracked = tracker.track("app-easy-1")
        self.assertEqual(tracked["application"]["status"], "prepared")
        self.assertEqual(tracked["preparation"]["revision_digest"], "sha256:easy1")

    def test_medium_simulation_peer_critique_reformulation_and_partial_facts(self):
        """MEDIUM: Round 1 triggers verification critique -> Round 2 reformulates with hints -> partial prep."""
        queries_seen = []

        def fake_plan(user_request, workflow_id, parent_task_id, allow_cloud_processing=False):
            return (
                {"keywords": ["ai", "research", "intern"], "locations": ["Bengaluru"]},
                [{"adapter": "web", "query": "ai research intern Bengaluru"}],
                ["ai research intern Bengaluru"],
                {"agent_name": "discovery_planner", "status": "succeeded"},
            )

        def fake_search(queries, max_results_per_query=3):
            queries_seen.append(list(queries))
            round_idx = len(queries_seen)
            return {
                "queries_executed": len(queries),
                "successful_queries": len(queries),
                "empty_queries": 0,
                "failed_queries": 0,
                "results": [
                    {
                        "url": f"https://example.org/ai-{round_idx}",
                        "title": f"AI Research Intern {round_idx}",
                        "snippet": "Apply now",
                        "adapter": "web",
                    }
                ],
                "total_unique_results": round_idx,
                "search_types_used": ["text"],
                "query_categories_used": ["general"],
                "source_adapters_found": {"web": round_idx},
            }

        def fake_resolve(results, processor):
            for item in results:
                is_round_1 = item["url"].endswith("-1")
                processor.output_records.append({
                    "opportunity_id": f"opp-med-{item['url'][-1]}",
                    "extraction": {
                        "opportunity_title": item["title"],
                        "organization": "Unknown Org" if is_round_1 else "Verified AI Lab",
                    },
                    "evidence_validation": {
                        "field_validation": {
                            "opportunity_title": {"status": "supported_by_source_quote"},
                            "organization": {"status": "missing" if is_round_1 else "supported_by_source_quote"},
                        }
                    },
                    "source": {"url": item["url"], "adapter": "web"},
                    "verification": {"fraud_risk": {"level": "elevated_review" if is_round_1 else "low"}},
                    "eligibility": {"status": "needs_review" if is_round_1 else "met"},
                    "ranking": {"score": 55.0 if is_round_1 else 88.0},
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
                user_request="Find AI research internships in Bengaluru",
                max_results=2,
            )

        self.assertEqual(len(queries_seen), 2)
        self.assertIn("official careers", " ".join(queries_seen[1]))
        self.assertEqual(result["agentic_loop"]["stop_reason"], "target_vacancies_reached")
        self.assertGreaterEqual(result["peer_collaboration"]["by_type"].get("request_refinement", 0), 1)

        # Partial candidate facts: unconfirmed facts must be ignored, unknown question stays None
        class _FakePrepService:
            def __init__(self):
                self.agent = ApplicationPreparationAgent()

            def prepare(self, application_id, questions):
                return self.agent.prepare(
                    application={"application_id": application_id},
                    opportunity=result["opportunities"][0],
                    candidate_facts=[
                        {"fact_key": "full_name", "value": "Asha Rao", "verification_status": "user_confirmed"},
                        {"fact_key": "gpa", "value": "9.5", "verification_status": "unverified"},
                    ],
                    questions=questions,
                )

        prep_out = run_application_preparation(
            "app-med-1",
            service=_FakePrepService(),
            application_questions=[{"field_id": "q_gpa", "label": "GPA", "candidate_fact_key": "gpa"}],
        )
        self.assertEqual(prep_out["status"], "prepared")
        self.assertIsNone(prep_out["preparation"]["documents"]["answers"][0]["answer"])

    def test_hard_simulation_fallback_dedup_low_yield_and_privacy_guards(self):
        """HARD: Planner LLM failure -> deterministic fallback, duplicate URLs, low yield termination, strict guards."""
        def failing_plan(*args, **kwargs):
            raise RuntimeError("Cloud quota exhausted and local Ollama offline")

        def duplicate_empty_search(queries, max_results_per_query=3):
            return {
                "queries_executed": len(queries),
                "successful_queries": 0,
                "empty_queries": len(queries),
                "failed_queries": 0,
                "results": [
                    {
                        "url": "https://example.org/duplicate-only",
                        "title": "Duplicate Listing",
                        "snippet": "Apply",
                        "adapter": "web",
                    }
                ],
                "total_unique_results": 1,
                "search_types_used": ["text"],
                "query_categories_used": ["general"],
                "source_adapters_found": {"web": 1},
            }

        def empty_resolve(results, processor):
            # Simulate extraction finding 0 valid individual vacancies
            return None

        def fake_build(plan, source_queries, search_report, processor):
            return {
                "opportunities": processor.output_records,
                "summary": {
                    "sources_discovered": search_report.get("total_unique_results", 0),
                    "individual_opportunities_extracted": 0,
                    "failures": 0,
                },
                "search": search_report,
                "agent_runs": processor.agent_runs,
            }

        with (
            patch("app.graph.agentic_nodes.plan_discovery", side_effect=failing_plan),
            patch("app.graph.agentic_nodes.search_internships", side_effect=duplicate_empty_search),
            patch("app.graph.agentic_nodes.resolve_search_results", side_effect=empty_resolve),
            patch("app.graph.agentic_nodes.build_workflow_result", side_effect=fake_build),
        ):
            result = run_supervised_workflow(
                user_request="Find quantum computing internships",
                max_results=3,
            )

        self.assertEqual(result["agentic_loop"]["stop_reason"], "diminishing_returns_low_novelty")
        self.assertEqual(result["agentic_loop"]["rounds_executed"], 2)
        self.assertEqual(result["opportunities"], [])
        self.assertGreaterEqual(result["peer_collaboration"]["total_messages"], 4)

        # Privacy & refusal guards under hard edge cases
        msgs = post_peer_message(
            [],
            workflow_id="wf-hard",
            sender_agent="candidate_profile",
            recipient_agent="eligibility_assessment",
            message_type="handoff",
            privacy_classification="public",
        )
        self.assertEqual(msgs[0]["privacy_classification"], "candidate_profile")
        self.assertEqual(summarize_peer_collaboration(msgs)["total_messages"], 1)

        with self.assertRaises(ValueError):
            ApplicationPreparationAgent().prepare(
                application={"application_id": "app-hard"},
                opportunity={"extraction": {}, "evidence_validation": {"field_validation": {}}},
                candidate_facts=[{"fact_key": "full_name", "value": "No", "verification_status": "unverified"}],
            )

        with self.assertRaises(KeyError):
            ApplicationTrackingAgent(_InMemoryAppStore()).track("missing-app-id")

        with self.assertRaises(ValueError):
            get_agent_profile("nonexistent_agent")

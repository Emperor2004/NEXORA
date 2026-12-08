"""Comprehensive permutation matrix tests across all 12 specialized NEXORA agents."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.agents.application_preparation_agent import ApplicationPreparationAgent
from app.agents.application_tracking_agent import ApplicationTrackingAgent
from app.agents.opportunity_extraction_agent import classify_document, normalize_text
from app.agents.registry import AGENT_PROFILES, get_agent_profile
from app.graph.agentic_nodes import (
    finalize_node,
    plan_node,
    process_node,
    reflect_node,
    reformulate_node,
    search_node,
)
from app.graph.application_workflow import run_application_preparation
from app.graph.nodes import supervisor_node
from app.services.agent_bus import (
    consume_peer_messages,
    peek_peer_messages,
    post_peer_message,
    summarize_peer_collaboration,
)


class _PermutationStore:
    def __init__(self):
        self.apps = {
            "app-prepared": {"application_id": "app-prepared", "status": "prepared"},
            "app-draft": {"application_id": "app-draft", "status": "draft"},
        }
        self.preps = {"app-prepared": {"revision_digest": "dig-1"}}
        self.subs = {"app-prepared": [{"attempt_id": "sub-1", "status": "confirmed"}]}

    def get_application(self, application_id):
        return self.apps.get(application_id)

    def latest_preparation(self, application_id):
        return self.preps.get(application_id)

    def list_submission_attempts(self, application_id):
        return list(self.subs.get(application_id, []))


class All12AgentPermutationsTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmpdir.name) / "test_permutations.sqlite3")
        self.env_patch = patch.dict(os.environ, {"NEXORA_DB_PATH": self.db_path}, clear=False)
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()
        self.tmpdir.cleanup()

    def test_01_workflow_supervisor_permutations(self):
        """Permute workflow_supervisor outcomes: succeeded, partial, no_results, error."""
        cases = [
            ("succeeded", {"sources_discovered": 3, "failures": 0}, "succeeded"),
            ("partial", {"sources_discovered": 3, "failures": 1}, "partial"),
            ("no_results", {"sources_discovered": 0, "failures": 0}, "no_results"),
        ]
        for label, summary, expected_status in cases:
            with self.subTest(case=label):
                def fake_runner(**kwargs):
                    return {
                        "summary": summary,
                        "opportunities": [],
                        "agent_runs": [],
                        "errors": [],
                    }

                out = supervisor_node(
                    {
                        "workflow_id": f"wf-{label}",
                        "user_request": "Find software engineering internships",
                        "max_results": 5,
                    },
                    config={"configurable": {"workflow_runner": fake_runner}},
                )
                self.assertEqual(out["workflow_status"], expected_status)

        with self.subTest(case="runner_exception"):
            def failing_runner(**kwargs):
                raise RuntimeError("boom")

            out = supervisor_node(
                {
                    "workflow_id": "wf-err",
                    "user_request": "Find software engineering internships",
                    "max_results": 5,
                },
                config={"configurable": {"workflow_runner": failing_runner}},
            )
            self.assertEqual(out["workflow_status"], "terminal_failure")
            self.assertTrue(out["errors"])

    def test_02_candidate_profile_and_privacy_permutations(self):
        """Permute candidate_profile privacy enforcement across peer recipients."""
        profile = get_agent_profile("candidate_profile")
        self.assertEqual(profile.privacy_classification, "candidate_profile")
        self.assertEqual(profile.allowed_providers, ())

        for requested_privacy in ("public", "public_source_content", "user_provided", "candidate_profile"):
            for recipient in ("eligibility_assessment", "ranking_recommendation", "application_preparation"):
                with self.subTest(requested=requested_privacy, recipient=recipient):
                    msgs = post_peer_message(
                        [],
                        workflow_id="wf-priv",
                        sender_agent="candidate_profile",
                        recipient_agent=recipient,
                        message_type="handoff",
                        privacy_classification=requested_privacy,
                    )
                    self.assertEqual(msgs[0]["privacy_classification"], "candidate_profile")

    def test_03_discovery_planner_and_reformulator_permutations(self):
        """Permute discovery_planner: LLM plan vs fallback, hints vs no hints, exhausted variants."""
        with self.subTest(mode="llm_plan"):
            def fake_plan(user_request, workflow_id, parent_task_id, allow_cloud_processing=False):
                return (
                    {"keywords": ["ml", "intern"]},
                    [{"adapter": "web", "query": "ml intern"}],
                    ["ml intern"],
                    {"agent_name": "discovery_planner", "status": "succeeded"},
                )

            with patch("app.graph.agentic_nodes.plan_discovery", side_effect=fake_plan):
                state = plan_node({"user_request": "Find ML internships"})
            self.assertEqual(state["discovery_plan"]["keywords"], ["ml", "intern"])
            self.assertEqual(len(state["peer_messages"]), 1)
            self.assertEqual(state["peer_messages"][0]["recipient_agent"], "multi_source_discovery")

        with self.subTest(mode="deterministic_fallback"):
            with patch("app.graph.agentic_nodes.plan_discovery", side_effect=RuntimeError("offline")):
                state = plan_node({"user_request": "Find data science roles"})
            self.assertEqual(state["discovery_plan"]["planning_mode"], "deterministic_fallback")
            self.assertEqual(state["agent_runs"][0]["status"], "fallback")

        for hints in ([], ["official careers"], ["direct apply", "ats"]):
            with self.subTest(hints=hints):
                msgs = post_peer_message(
                    [],
                    workflow_id="wf-ref",
                    sender_agent="verification_fraud_risk",
                    recipient_agent="discovery_planner",
                    message_type="request_refinement",
                    payload={"hints": hints},
                )
                out = reformulate_node({
                    "workflow_id": "wf-ref",
                    "user_request": "Find backend internships",
                    "discovery_plan": {"keywords": ["backend", "intern"]},
                    "seen_queries": ["backend intern"],
                    "refinement_hints": hints,
                    "peer_messages": msgs,
                })
                self.assertTrue(out["pending_queries"])
                self.assertTrue(all(q not in ["backend intern"] for q in out["pending_queries"]))

    def test_04_multi_source_discovery_dedup_permutations(self):
        """Permute multi_source_discovery: fresh URLs, all-duplicate URLs, empty results."""
        cases = [
            ("fresh", ["https://a.com/1", "https://a.com/2"], ["https://a.com/1"], 1),
            ("all_dup", ["https://a.com/1"], ["https://a.com/1"], 0),
            ("empty", [], ["https://a.com/1"], 0),
        ]
        for label, returned_urls, seen_urls, expected_new in cases:
            with self.subTest(case=label):
                def fake_search(queries, max_results_per_query=3):
                    return {
                        "queries_executed": 1,
                        "successful_queries": 1 if returned_urls else 0,
                        "empty_queries": 0 if returned_urls else 1,
                        "failed_queries": 0,
                        "results": [{"url": u, "title": "Job", "adapter": "web"} for u in returned_urls],
                        "total_unique_results": len(returned_urls),
                        "search_types_used": ["text"],
                        "query_categories_used": ["general"],
                        "source_adapters_found": {"web": len(returned_urls)},
                    }

                with patch("app.graph.agentic_nodes.search_internships", side_effect=fake_search):
                    out = search_node({
                        "workflow_id": f"wf-{label}",
                        "pending_queries": ["python intern"],
                        "seen_urls": seen_urls,
                        "search_rounds": 0,
                        "peer_messages": [],
                    })
                self.assertEqual(len(out["round_results"]), expected_new)
                self.assertEqual(out["search_rounds"], 1)
                self.assertEqual(out["peer_messages"][-1]["recipient_agent"], "source_resolution")

    def test_05_opportunity_extractor_and_document_retrieval_permutations(self):
        """Permute classify_document & normalize_text across ATS, LinkedIn, and login walls."""
        cases = [
            ("greenhouse", "Role", "https://boards.greenhouse.io/acme/jobs/123", "Apply here", "individual_announcement"),
            ("lever", "Role", "https://jobs.lever.co/acme/123", "Apply here", "individual_announcement"),
            ("ashby", "Role", "https://jobs.ashbyhq.com/acme/jobs/123", "Apply here", "individual_announcement"),
            ("workable", "Role", "https://apply.workable.com/acme/j/ABC123/", "Apply here", "individual_announcement"),
            ("linkedin_view", "Role", "https://www.linkedin.com/jobs/view/999/", "Job description", "individual_announcement"),
            ("linkedin_wall", "Sign In", "https://www.linkedin.com/jobs/view/999/", "Join or sign in to find your next job", "unknown"),
        ]
        for label, title, url, text, expected_kind in cases:
            with self.subTest(case=label):
                kind, _reason = classify_document(title, url, text)
                self.assertEqual(kind, expected_kind)
        self.assertEqual(normalize_text("  AI   Intern \n "), "ai intern")

    def test_06_verification_eligibility_ranking_and_reflect_permutations(self):
        """Permute process_node + reflect_node across risk levels, yield, and round budgets."""
        cases = [
            ("low_risk_target_met", 1, "low", 1, 1, "finalize", "target_vacancies_reached", 0),
            ("elevated_risk_continue", 1, "elevated_review", 2, 1, "reformulate", "continuing_for_higher_yield", 1),
            ("zero_ranked_continue", 0, "low", 2, 1, "reformulate", "continuing_for_higher_yield", 1),
            ("max_rounds_stop", 0, "low", 5, 3, "finalize", "max_rounds_exhausted", 1),
        ]
        for label, ranked_n, risk_level, max_res, rounds, exp_action, exp_reason, exp_ref_msgs in cases:
            with self.subTest(case=label):
                def fake_resolve(results, processor):
                    for i in range(ranked_n):
                        processor.output_records.append({
                            "opportunity_id": f"opp-{i}",
                            "verification": {"fraud_risk": {"level": risk_level}},
                            "eligibility": {"status": "met"},
                            "ranking": {"score": 80.0},
                        })

                with patch("app.graph.agentic_nodes.resolve_search_results", side_effect=fake_resolve):
                    proc_state = process_node({
                        "workflow_id": f"wf-{label}",
                        "round_results": [{"url": "https://example.org/1"}],
                        "search_rounds": rounds,
                        "max_results": max_res,
                        "peer_messages": [],
                    })
                ref_count = sum(
                    1 for m in proc_state["peer_messages"] if m["message_type"] == "request_refinement"
                )
                self.assertEqual(ref_count, exp_ref_msgs)

                refl = reflect_node({
                    **proc_state,
                    "max_results": max_res,
                    "search_rounds": rounds,
                    "max_rounds": 3,
                    "consecutive_low_yield": 0,
                })
                self.assertEqual(refl["next_action"], exp_action)
                self.assertEqual(refl["stop_reason"], exp_reason)

    def test_07_application_preparation_and_tracking_permutations(self):
        """Permute ApplicationPreparationAgent, run_application_preparation, and ApplicationTrackingAgent."""
        prep = ApplicationPreparationAgent()
        opp = {
            "extraction": {"opportunity_title": "ML Intern", "organization": "Beta AI"},
            "evidence_validation": {
                "field_validation": {
                    "opportunity_title": {"status": "supported_by_source_quote"},
                    "organization": {"status": "supported_by_source_quote"},
                }
            },
            "source": {"url": "https://beta.ai/jobs/1"},
        }

        with self.subTest(case="all_confirmed_fact_types"):
            res = prep.prepare(
                application={"application_id": "app-1"},
                opportunity=opp,
                candidate_facts=[
                    {"fact_key": "full_name", "value": "Dev Patel", "verification_status": "user_confirmed"},
                    {"fact_key": "skills", "value": ["PyTorch", "SQL"], "verification_status": "user_confirmed"},
                    {"fact_key": "links", "value": {"github": "https://github.com/dev"}, "verification_status": "user_confirmed"},
                ],
                questions=[
                    {"field_id": "q1", "label": "Skills", "candidate_fact_key": "skills"},
                    {"field_id": "q2", "label": "Links", "candidate_fact_key": "links"},
                    {"field_id": "q3", "label": "Missing", "candidate_fact_key": "portfolio"},
                ],
            )
            answers = {a["question_id"]: a for a in res["documents"]["answers"]}
            self.assertEqual(answers["q1"]["answer"], "PyTorch, SQL")
            self.assertEqual(answers["q2"]["answer"], "github: https://github.com/dev")
            self.assertIsNone(answers["q3"]["answer"])
            self.assertEqual(answers["q3"]["status"], "needs_user_input")

        for exc_cls, expected_cat in ((KeyError, "record_not_found"), (RuntimeError, "RuntimeError")):
            with self.subTest(error_case=expected_cat):
                class _ErrService:
                    def prepare(self, app_id, questions):
                        raise exc_cls("fail")

                out = run_application_preparation("app-x", service=_ErrService())
                self.assertEqual(out["status"], "failed")
                self.assertEqual(out["error_category"], expected_cat)

        store = _PermutationStore()
        tracker = ApplicationTrackingAgent(store)
        for app_id, expected_status, has_prep in (
            ("app-prepared", "prepared", True),
            ("app-draft", "draft", False),
        ):
            with self.subTest(track=app_id):
                tracked = tracker.track(app_id)
                self.assertEqual(tracked["application"]["status"], expected_status)
                self.assertEqual(tracked["preparation"] is not None, has_prep)

    def test_08_peer_bus_message_type_and_broadcast_permutations(self):
        """Permute all 5 AgentMessageTypes, broadcast vs direct, and consume idempotency."""
        msgs = []
        for msg_type in ("handoff", "request_refinement", "critique", "corroboration_request", "status_update"):
            msgs = post_peer_message(
                msgs,
                workflow_id="wf-bus",
                sender_agent="source_resolution",
                recipient_agent="broadcast" if msg_type == "status_update" else "discovery_planner",
                message_type=msg_type,
                payload={"kind": msg_type},
            )

        self.assertEqual(len(msgs), 5)
        peeked = peek_peer_messages(msgs, recipient_agent="discovery_planner")
        self.assertEqual(len(peeked), 5)

        consumed_1, updated = consume_peer_messages(msgs, recipient_agent="discovery_planner")
        self.assertEqual(len(consumed_1), 5)
        consumed_2, _ = consume_peer_messages(updated, recipient_agent="discovery_planner")
        self.assertEqual(len(consumed_2), 0)

        summary = summarize_peer_collaboration(updated)
        self.assertEqual(summary["total_messages"], 5)
        self.assertEqual(summary["acknowledged_messages"], 5)

        with self.subTest(case="finalize_consumes_supervisor_handoff"):
            fin_msgs = post_peer_message(
                [],
                workflow_id="wf-fin",
                sender_agent="ranking_recommendation",
                recipient_agent="workflow_supervisor",
                message_type="handoff",
                payload={"accepted_count": 0},
            )
            with patch("app.graph.agentic_nodes.build_workflow_result", return_value={
                "opportunities": [],
                "summary": {"sources_discovered": 0, "failures": 0},
            }):
                fin = finalize_node({"workflow_id": "wf-fin", "peer_messages": fin_msgs})
            self.assertEqual(fin["workflow_status"], "no_results")
            self.assertEqual(fin["workflow_result"]["peer_collaboration"]["acknowledged_messages"], 1)

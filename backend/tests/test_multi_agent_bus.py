"""Tests for the 12-agent registry and privacy-aware peer-to-peer message bus."""

import unittest

from app.agents.registry import AGENT_PROFILES, get_agent_profile, list_agent_profiles
from app.services.agent_bus import (
    consume_peer_messages,
    peek_peer_messages,
    post_peer_message,
    summarize_peer_collaboration,
)


class MultiAgentRegistryAndBusTests(unittest.TestCase):
    def test_all_12_specialist_agents_are_registered(self):
        expected_agents = {
            "workflow_supervisor",
            "candidate_profile",
            "discovery_planner",
            "multi_source_discovery",
            "source_resolution",
            "document_retrieval",
            "opportunity_extractor",
            "verification_fraud_risk",
            "eligibility_assessment",
            "ranking_recommendation",
            "application_preparation",
            "application_tracking",
        }
        self.assertEqual(set(AGENT_PROFILES.keys()), expected_agents)
        self.assertEqual(len(list_agent_profiles()), 12)

        for name in (
            "workflow_supervisor",
            "candidate_profile",
            "eligibility_assessment",
            "ranking_recommendation",
            "application_preparation",
            "application_tracking",
        ):
            profile = get_agent_profile(name)
            self.assertEqual(profile.privacy_classification, "candidate_profile")
            self.assertEqual(profile.allowed_providers, ())

    def test_peer_bus_enforces_registered_agents_and_privacy(self):
        with self.assertRaises(ValueError):
            post_peer_message(
                [],
                workflow_id="wf-1",
                sender_agent="unknown_agent",
                recipient_agent="discovery_planner",
                message_type="handoff",
            )

        messages = post_peer_message(
            [],
            workflow_id="wf-1",
            sender_agent="eligibility_assessment",
            recipient_agent="workflow_supervisor",
            message_type="handoff",
            payload={"accepted_count": 2},
            privacy_classification="public",
        )
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["privacy_classification"], "candidate_profile")
        self.assertFalse(messages[0]["acknowledged"])

    def test_peer_bus_peek_consume_and_summarize(self):
        messages = post_peer_message(
            [],
            workflow_id="wf-2",
            sender_agent="verification_fraud_risk",
            recipient_agent="discovery_planner",
            message_type="request_refinement",
            round_number=1,
            payload={"hints": ["official careers"]},
        )
        messages = post_peer_message(
            messages,
            workflow_id="wf-2",
            sender_agent="discovery_planner",
            recipient_agent="multi_source_discovery",
            message_type="handoff",
            round_number=1,
            payload={"query_count": 3},
        )

        peeked = peek_peer_messages(messages, recipient_agent="discovery_planner")
        self.assertEqual(len(peeked), 1)
        self.assertFalse(messages[0]["acknowledged"])

        consumed, updated = consume_peer_messages(
            messages,
            recipient_agent="discovery_planner",
            message_types=("request_refinement",),
        )
        self.assertEqual(len(consumed), 1)
        self.assertTrue(consumed[0]["acknowledged"])
        self.assertTrue(updated[0]["acknowledged"])
        self.assertFalse(updated[1]["acknowledged"])

        summary = summarize_peer_collaboration(updated)
        self.assertEqual(summary["total_messages"], 2)
        self.assertEqual(summary["acknowledged_messages"], 1)
        self.assertEqual(summary["by_type"]["request_refinement"], 1)
        self.assertEqual(summary["by_type"]["handoff"], 1)
        self.assertEqual(
            summary["participating_agents"],
            ["discovery_planner", "multi_source_discovery", "verification_fraud_risk"],
        )

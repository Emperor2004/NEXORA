"""Stateless, privacy-aware peer-to-peer message bus for NEXORA LangGraph agents."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.agents.registry import AGENT_PROFILES, get_agent_profile
from app.schemas.agent import AgentMessageType, AgentPeerMessage, PrivacyClassification


def _validate_agent_name(agent_name: str, *, allow_broadcast: bool = False) -> None:
    if allow_broadcast and agent_name == "broadcast":
        return
    if agent_name not in AGENT_PROFILES:
        raise ValueError(f"Unknown peer agent '{agent_name}'")


def post_peer_message(
    messages: list[dict[str, Any]] | None,
    *,
    workflow_id: str,
    sender_agent: str,
    recipient_agent: str,
    message_type: AgentMessageType,
    payload: dict[str, Any] | None = None,
    round_number: int = 0,
    evidence_reference_ids: list[str] | None = None,
    privacy_classification: PrivacyClassification | None = None,
) -> list[dict[str, Any]]:
    """Validate and append a typed peer message to a copy of the workflow message log."""
    _validate_agent_name(sender_agent, allow_broadcast=False)
    _validate_agent_name(recipient_agent, allow_broadcast=True)

    sender_profile = get_agent_profile(sender_agent)
    effective_privacy = privacy_classification or sender_profile.privacy_classification
    if sender_profile.privacy_classification == "candidate_profile":
        effective_privacy = "candidate_profile"

    envelope = AgentPeerMessage(
        message_id=str(uuid4()),
        workflow_id=workflow_id,
        sender_agent=sender_agent,
        recipient_agent=recipient_agent,
        message_type=message_type,
        round_number=round_number,
        payload=dict(payload or {}),
        evidence_reference_ids=list(evidence_reference_ids or []),
        privacy_classification=effective_privacy,
        created_at=datetime.now(timezone.utc),
        acknowledged=False,
    )
    updated = list(messages or [])
    updated.append(envelope.model_dump(mode="json"))
    return updated


def peek_peer_messages(
    messages: list[dict[str, Any]] | None,
    *,
    recipient_agent: str,
    message_types: tuple[AgentMessageType, ...] | None = None,
    only_unacknowledged: bool = True,
) -> list[dict[str, Any]]:
    """Return peer messages addressed to `recipient_agent` (or broadcast) without mutating."""
    _validate_agent_name(recipient_agent, allow_broadcast=False)
    matched: list[dict[str, Any]] = []
    for item in messages or []:
        if item.get("recipient_agent") not in {recipient_agent, "broadcast"}:
            continue
        if only_unacknowledged and item.get("acknowledged", False):
            continue
        if message_types and item.get("message_type") not in message_types:
            continue
        matched.append(dict(item))
    return matched


def consume_peer_messages(
    messages: list[dict[str, Any]] | None,
    *,
    recipient_agent: str,
    message_types: tuple[AgentMessageType, ...] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Acknowledge and return unacknowledged peer messages for `recipient_agent`."""
    _validate_agent_name(recipient_agent, allow_broadcast=False)
    consumed: list[dict[str, Any]] = []
    updated: list[dict[str, Any]] = []
    for item in messages or []:
        copy = dict(item)
        is_target = copy.get("recipient_agent") in {recipient_agent, "broadcast"}
        is_type = not message_types or copy.get("message_type") in message_types
        if is_target and is_type and not copy.get("acknowledged", False):
            copy["acknowledged"] = True
            consumed.append(dict(copy))
        updated.append(copy)
    return consumed, updated


def summarize_peer_collaboration(messages: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Build an observable summary of peer-to-peer handoffs and critiques."""
    items = list(messages or [])
    by_type: dict[str, int] = {}
    participants: set[str] = set()
    acknowledged = 0
    for item in items:
        msg_type = str(item.get("message_type") or "unknown")
        by_type[msg_type] = by_type.get(msg_type, 0) + 1
        if item.get("sender_agent"):
            participants.add(str(item["sender_agent"]))
        recipient = item.get("recipient_agent")
        if recipient and recipient != "broadcast":
            participants.add(str(recipient))
        if item.get("acknowledged"):
            acknowledged += 1
    return {
        "total_messages": len(items),
        "acknowledged_messages": acknowledged,
        "by_type": by_type,
        "participating_agents": sorted(participants),
    }

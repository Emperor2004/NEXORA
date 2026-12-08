"""Multi-node cyclic agentic graph nodes for adaptive NEXORA discovery."""

from datetime import datetime, timezone
import logging
import re
from uuid import uuid4

from app.services.agent_bus import (
    consume_peer_messages,
    peek_peer_messages,
    post_peer_message,
    summarize_peer_collaboration,
)
from app.services.company_research_service import CompanyResearchService
from app.services.opportunity_store import LocalOpportunityStore
from app.services.query_reformulator import QueryReformulator
from app.services.search_service import search_internships
from app.services.source_adapters import build_source_queries
from app.services.workflow_document_processor import WorkflowDocumentProcessor
from app.services.workflow_planner import MAX_SEARCH_QUERIES, plan_discovery
from app.services.workflow_result_builder import build_workflow_result
from app.services.workflow_source_resolver import resolve_search_results

logger = logging.getLogger("nexora.graph.agentic")

MAX_RESULTS_PER_QUERY = 3
DEFAULT_MAX_ROUNDS = 3


def _merge_search_reports(existing: dict, incoming: dict) -> dict:
    if not existing:
        return dict(incoming)
    merged = dict(existing)
    for key in ("queries_executed", "successful_queries", "empty_queries", "failed_queries"):
        merged[key] = existing.get(key, 0) + incoming.get(key, 0)

    seen = {item.get("url") for item in existing.get("results", []) if item.get("url")}
    combined_results = list(existing.get("results", []))
    for item in incoming.get("results", []):
        url = item.get("url")
        if url and url not in seen:
            seen.add(url)
            combined_results.append(item)
    merged["results"] = combined_results
    merged["total_unique_results"] = len(combined_results)

    for list_key in ("search_types_used", "query_categories_used"):
        merged[list_key] = sorted(
            set(existing.get(list_key, [])) | set(incoming.get(list_key, []))
        )

    adapters = dict(existing.get("source_adapters_found", {}))
    for k, v in incoming.get("source_adapters_found", {}).items():
        adapters[k] = adapters.get(k, 0) + v
    merged["source_adapters_found"] = adapters
    return merged


def _build_fallback_plan(user_request: str, workflow_id: str, reason: str):
    """Build a deterministic search plan when the LLM planner provider is unavailable."""
    cleaned = re.sub(r"\s+", " ", user_request).strip()
    stop_words = {"for", "and", "the", "with", "from", "that", "this", "into", "about", "looking"}
    tokens = [
        tok for tok in re.findall(r"[A-Za-z0-9+#.-]{3,}", cleaned)
        if tok.lower() not in stop_words
    ]
    keywords = list(dict.fromkeys(tokens))[:6]
    base_queries = [cleaned]
    if "intern" not in cleaned.lower():
        base_queries.append(f"{cleaned} internship")
    base_queries.append(f"{cleaned} apply")

    plan = {
        "intent": cleaned,
        "keywords": keywords,
        "search_queries": base_queries,
        "planning_mode": "deterministic_fallback",
    }
    intent = " ".join((cleaned, *keywords[:5])).strip()
    source_queries = build_source_queries(intent)
    planned_queries = [
        {"query": q, "search_type": "text", "adapter": "fallback_planner"}
        for q in base_queries
    ]
    queries = (planned_queries + source_queries)[:min(6, MAX_SEARCH_QUERIES)]
    planner_run = {
        "agent_name": "discovery_planner",
        "workflow_id": workflow_id,
        "status": "fallback",
        "fallback_reason": reason,
    }
    return plan, source_queries, queries, planner_run


def plan_node(state):
    """Agentic planning node: turns user_request into a structured DiscoveryPlan & queries."""
    workflow_id = state.get("workflow_id") or str(uuid4())
    parent_task_id = state.get("parent_task_id") or str(uuid4())
    try:
        plan, source_queries, queries, planner_run = plan_discovery(
            state["user_request"],
            workflow_id,
            parent_task_id,
            allow_cloud_processing=state.get("allow_cloud_processing", False),
        )
    except RuntimeError as exc:
        logger.warning(
            "Discovery planner LLM unavailable (%s); using deterministic fallback plan.",
            exc,
        )
        plan, source_queries, queries, planner_run = _build_fallback_plan(
            state["user_request"],
            workflow_id,
            str(exc),
        )
    seen_queries = []
    for q in queries:
        q_text = q.get("query", "") if isinstance(q, dict) else str(q)
        if q_text:
            seen_queries.append(q_text)

    peer_messages = post_peer_message(
        state.get("peer_messages"),
        workflow_id=workflow_id,
        sender_agent="discovery_planner",
        recipient_agent="multi_source_discovery",
        message_type="handoff",
        round_number=0,
        payload={
            "query_count": len(queries),
            "keywords": list((plan.get("keywords") or [])[:6]),
        },
    )

    return {
        "workflow_id": workflow_id,
        "parent_task_id": parent_task_id,
        "discovery_plan": plan,
        "source_queries": source_queries,
        "pending_queries": queries,
        "seen_queries": seen_queries,
        "seen_urls": [],
        "search_rounds": 0,
        "max_rounds": state.get("max_rounds") or DEFAULT_MAX_ROUNDS,
        "consecutive_low_yield": 0,
        "extracted_opportunities": [],
        "review_queue": [],
        "errors": [],
        "agent_runs": [planner_run],
        "peer_messages": peer_messages,
        "refinement_hints": [],
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def search_node(state):
    """Execute one bounded search round over pending_queries and deduplicate URLs."""
    workflow_id = state.get("workflow_id") or str(uuid4())
    next_round = (state.get("search_rounds") or 0) + 1
    _consumed, peer_messages = consume_peer_messages(
        state.get("peer_messages"),
        recipient_agent="multi_source_discovery",
        message_types=("handoff", "request_refinement"),
    )

    pending = state.get("pending_queries") or []
    report = search_internships(
        queries=pending,
        max_results_per_query=MAX_RESULTS_PER_QUERY,
    )
    seen_urls = set(state.get("seen_urls") or [])
    new_results = []
    for item in report.get("results", []):
        url = item.get("url")
        if url and url not in seen_urls:
            seen_urls.add(url)
            new_results.append(item)

    merged_report = _merge_search_reports(state.get("search_report") or {}, report)
    peer_messages = post_peer_message(
        peer_messages,
        workflow_id=workflow_id,
        sender_agent="multi_source_discovery",
        recipient_agent="source_resolution",
        message_type="handoff",
        round_number=next_round,
        payload={
            "new_results_count": len(new_results),
            "total_unique_results": merged_report.get("total_unique_results", 0),
        },
    )
    return {
        "search_report": merged_report,
        "round_results": new_results,
        "seen_urls": list(seen_urls),
        "search_rounds": next_round,
        "peer_messages": peer_messages,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def process_node(state):
    """Fetch, cascade-extract, verify, and assess eligibility for new round results."""
    workflow_id = state.get("workflow_id") or str(uuid4())
    parent_task_id = state.get("parent_task_id")
    current_round = state.get("search_rounds") or 0
    _consumed, peer_messages = consume_peer_messages(
        state.get("peer_messages"),
        recipient_agent="source_resolution",
        message_types=("handoff",),
    )

    max_results = state.get("max_results", 5)
    existing_opps = list(state.get("extracted_opportunities") or [])
    remaining = max(0, max_results - len(existing_opps))

    if remaining == 0 or not state.get("round_results"):
        return {
            "last_round_new_count": 0,
            "peer_messages": peer_messages,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    processor = WorkflowDocumentProcessor(
        workflow_id=workflow_id,
        candidate_profile=state.get("candidate_profile"),
        max_results=remaining,
        parent_task_id=parent_task_id,
        store=LocalOpportunityStore(),
    )
    processor.set_company_research(CompanyResearchService())
    resolve_search_results(state.get("round_results", []), processor)

    new_opps = list(processor.output_records)
    combined_opps = existing_opps + new_opps
    combined_docs = list(state.get("retrieved_documents") or []) + list(processor.retrieved_documents)
    combined_runs = list(state.get("agent_runs") or []) + list(processor.agent_runs)
    combined_errors = list(state.get("errors") or []) + list(processor.errors)
    combined_review = list(state.get("review_queue") or []) + list(processor.listing_match_review)

    new_ranked_count = sum(bool(item.get("ranking")) for item in new_opps)
    elevated_risk_count = sum(
        1
        for item in new_opps
        if item.get("verification", {}).get("fraud_risk", {}).get("level") == "elevated_review"
    )
    if elevated_risk_count > 0 or new_ranked_count == 0:
        peer_messages = post_peer_message(
            peer_messages,
            workflow_id=workflow_id,
            sender_agent="verification_fraud_risk",
            recipient_agent="discovery_planner",
            message_type="request_refinement",
            round_number=current_round,
            payload={
                "reason": "elevated_risk_or_low_yield",
                "elevated_risk_count": elevated_risk_count,
                "new_ranked_count": new_ranked_count,
                "hints": ["official careers", "direct apply"],
            },
        )

    peer_messages = post_peer_message(
        peer_messages,
        workflow_id=workflow_id,
        sender_agent="ranking_recommendation",
        recipient_agent="workflow_supervisor",
        message_type="handoff",
        round_number=current_round,
        payload={
            "accepted_count": sum(bool(item.get("ranking")) for item in combined_opps),
            "round_new_ranked": new_ranked_count,
        },
        privacy_classification="candidate_profile",
    )

    return {
        "extracted_opportunities": combined_opps,
        "resolved_opportunities": combined_opps,
        "retrieved_documents": combined_docs,
        "agent_runs": combined_runs,
        "errors": combined_errors,
        "review_queue": combined_review,
        "peer_messages": peer_messages,
        "last_round_new_count": new_ranked_count,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def reflect_node(state):
    """Agentic reflection: evaluate yield, peer critiques, and budgets to decide next step."""
    extracted = state.get("extracted_opportunities") or []
    accepted_count = sum(bool(item.get("ranking")) for item in extracted)
    max_results = state.get("max_results", 5)
    rounds = state.get("search_rounds") or 0
    max_rounds = state.get("max_rounds") or DEFAULT_MAX_ROUNDS
    last_new = state.get("last_round_new_count") or 0
    low_yield = 0 if last_new > 0 else (state.get("consecutive_low_yield") or 0) + 1

    pending_refinements = peek_peer_messages(
        state.get("peer_messages"),
        recipient_agent="discovery_planner",
        message_types=("request_refinement", "critique"),
    )
    hints: list[str] = []
    for msg in pending_refinements:
        for hint in msg.get("payload", {}).get("hints", []):
            if isinstance(hint, str) and hint not in hints:
                hints.append(hint)

    if accepted_count >= max_results:
        action, reason = "finalize", "target_vacancies_reached"
    elif rounds >= max_rounds:
        action, reason = "finalize", "max_rounds_exhausted"
    elif low_yield >= 2:
        action, reason = "finalize", "diminishing_returns_low_novelty"
    else:
        action, reason = "reformulate", "continuing_for_higher_yield"

    logger.info(
        "Agentic reflect: round=%d/%d extracted=%d/%d last_new=%d action=%s reason=%s peer_refinements=%d",
        rounds, max_rounds, len(extracted), max_results, last_new, action, reason, len(pending_refinements),
    )
    return {
        "consecutive_low_yield": low_yield,
        "refinement_hints": hints,
        "next_action": action,
        "stop_reason": reason,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def reformulate_node(state):
    """Generate fresh, never-repeated query reformulations using peer critique hints."""
    workflow_id = state.get("workflow_id") or str(uuid4())
    current_round = state.get("search_rounds") or 0
    consumed_refinements, peer_messages = consume_peer_messages(
        state.get("peer_messages"),
        recipient_agent="discovery_planner",
        message_types=("request_refinement", "critique"),
    )

    reformulator = QueryReformulator()
    seen_queries = list(state.get("seen_queries") or [])
    for q in seen_queries:
        reformulator.record_query(q)

    plan = state.get("discovery_plan") or {}
    keywords = plan.get("keywords") or []
    base_query = " ".join(keywords[:3]) if keywords else state["user_request"]
    hints = list(state.get("refinement_hints") or [])
    for msg in consumed_refinements:
        for hint in msg.get("payload", {}).get("hints", []):
            if isinstance(hint, str) and hint not in hints:
                hints.append(hint)
    if hints:
        base_query = f"{base_query} {hints[0]}".strip()

    variants = reformulator.reformulate(base_query, max_variants=3)

    if not variants:
        return {
            "pending_queries": [],
            "peer_messages": peer_messages,
            "next_action": "finalize",
            "stop_reason": "no_new_query_variants",
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    seen_queries.extend(variants)
    peer_messages = post_peer_message(
        peer_messages,
        workflow_id=workflow_id,
        sender_agent="discovery_planner",
        recipient_agent="multi_source_discovery",
        message_type="handoff",
        round_number=current_round,
        payload={
            "query_count": len(variants),
            "applied_hints": hints[:2],
        },
    )
    return {
        "pending_queries": variants,
        "seen_queries": seen_queries,
        "peer_messages": peer_messages,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def route_after_reflect(state) -> str:
    return state.get("next_action", "finalize")


def route_after_reformulate(state) -> str:
    return "search" if state.get("pending_queries") else "finalize"


def finalize_node(state):
    """Rank, verify, persist, and assemble the final WorkflowRunResult."""
    workflow_id = state.get("workflow_id") or str(uuid4())
    _consumed, peer_messages = consume_peer_messages(
        state.get("peer_messages"),
        recipient_agent="workflow_supervisor",
        message_types=("handoff", "status_update"),
    )

    processor = WorkflowDocumentProcessor(
        workflow_id=workflow_id,
        candidate_profile=state.get("candidate_profile"),
        max_results=state.get("max_results", 5),
        parent_task_id=state.get("parent_task_id"),
        store=LocalOpportunityStore(),
    )
    processor.output_records = list(state.get("extracted_opportunities") or [])
    processor.retrieved_documents = list(state.get("retrieved_documents") or [])
    processor.agent_runs = list(state.get("agent_runs") or [])
    processor.errors = list(state.get("errors") or [])
    processor.listing_match_review = list(state.get("review_queue") or [])

    workflow_result = build_workflow_result(
        state.get("discovery_plan") or {},
        state.get("source_queries") or [],
        state.get("search_report") or {},
        processor,
    )
    workflow_result["agentic_loop"] = {
        "rounds_executed": state.get("search_rounds", 1),
        "stop_reason": state.get("stop_reason", "completed"),
        "queries_issued": len(state.get("seen_queries") or []),
    }
    workflow_result["peer_collaboration"] = summarize_peer_collaboration(peer_messages)

    summary = workflow_result.get("summary", {})
    if summary.get("sources_discovered") == 0:
        workflow_status = "no_results"
    else:
        workflow_status = "partial" if summary.get("failures", 0) else "succeeded"

    return {
        "workflow_result": workflow_result,
        "workflow_status": workflow_status,
        "peer_messages": peer_messages,
        "rankings": [
            item.get("ranking", {}) for item in workflow_result.get("opportunities", [])
        ],
        "verification_reports": [
            item.get("verification", {}) for item in workflow_result.get("opportunities", [])
        ],
        "eligibility_assessments": [
            item.get("eligibility", {}) for item in workflow_result.get("opportunities", [])
        ],
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


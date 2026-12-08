from datetime import datetime, timezone
import logging
from uuid import uuid4

from app.agents.discovery_agent import DiscoveryAgent
from app.agents.registry import get_agent_profile
from app.services.agent_runtime import create_agent_task, run_agent_task


logger = logging.getLogger("nexora.graph")
discovery_agent = DiscoveryAgent()


def discovery_node(state):
    workflow_id = state.get("workflow_id") or str(uuid4())
    profile = get_agent_profile("discovery_planner")
    task = create_agent_task(
        "discovery_planner",
        workflow_id,
        {
            "user_request": state["user_request"],
            "allow_cloud_processing": state.get("allow_cloud_processing", False),
        },
        privacy_classification="user_provided",
        allow_cloud_processing=state.get("allow_cloud_processing", False),
    )
    result = run_agent_task(
        task,
        lambda payload: discovery_agent.execute(
            payload["user_request"],
            timeout_seconds=profile.timeout_seconds,
            max_output_tokens=profile.max_output_tokens,
            allowed_providers=profile.allowed_providers,
            allow_cloud_processing=payload.get("allow_cloud_processing", False),
        ),
    )
    if result.status != "succeeded":
        from app.graph.agentic_nodes import _build_fallback_plan

        reason = "; ".join(result.warnings) or result.status
        logger.warning(
            "Discovery planning LLM unavailable (%s); using deterministic fallback plan: workflow_id=%s",
            reason,
            workflow_id,
        )
        plan, _source_queries, _queries, fallback_run = _build_fallback_plan(
            state["user_request"],
            workflow_id,
            reason=reason,
        )
        return {
            "workflow_id": workflow_id,
            "plan": plan,
            "discovery_plan": plan,
            "error": "",
            "workflow_status": "succeeded",
            "agent_runs": [result.model_dump(mode="json"), fallback_run],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    return {
        "workflow_id": workflow_id,
        "plan": result.structured_output,
        "discovery_plan": result.structured_output,
        "error": "",
        "workflow_status": "succeeded",
        "agent_runs": [result.model_dump(mode="json")],
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def supervisor_node(state, config=None):
    from app.services.internship_workflow_service import InternshipWorkflow

    workflow_id = state.get("workflow_id") or str(uuid4())
    profile = get_agent_profile("workflow_supervisor")
    payload = {
        "user_request": state["user_request"],
        "candidate_profile": state.get("candidate_profile"),
        "max_results": state.get("max_results", 5),
        "allow_cloud_processing": state.get("allow_cloud_processing", False),
    }
    task = create_agent_task(
        "workflow_supervisor",
        workflow_id,
        payload,
        privacy_classification=(
            "candidate_profile" if payload["candidate_profile"] else "user_provided"
        ),
        allow_cloud_processing=payload["allow_cloud_processing"],
    )
    runner = (config or {}).get("configurable", {}).get("workflow_runner")
    if runner is None:
        runner = InternshipWorkflow().run
    def execute_workflow(task_input):
        runner_options = {
            "user_request": task_input["user_request"],
            "candidate_profile": task_input["candidate_profile"],
            "max_results": task_input["max_results"],
            "workflow_id": workflow_id,
            "parent_task_id": task.task_id,
        }
        if task_input["allow_cloud_processing"]:
            runner_options["allow_cloud_processing"] = True
        return runner(**runner_options)

    result = run_agent_task(task, execute_workflow)
    if result.status != "succeeded":
        return {
            "workflow_id": workflow_id,
            "workflow_status": result.status,
            "workflow_result": {},
            "errors": [{"stage": "supervisor", "message": warning}
                       for warning in result.warnings],
            "agent_runs": [result.model_dump(mode="json")],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    workflow_result = result.structured_output
    summary = workflow_result.get("summary", {})
    if summary.get("sources_discovered") == 0:
        workflow_status = "no_results"
    else:
        workflow_status = "partial" if summary.get("failures", 0) else "succeeded"
    audit_result = result.model_copy(update={
        "status": workflow_status,
        "structured_output": {"summary": summary},
    })
    agent_runs = workflow_result.get("agent_runs", [])
    agent_runs.insert(0, audit_result.model_dump(mode="json"))
    errors = workflow_result.get("errors", [])
    review_queue = list(workflow_result.get("url_match_review", []))
    review_queue.extend(
        {
            "opportunity_id": item.get("opportunity_id"),
            "source_url": item.get("source", {}).get("url"),
            "record_status": item.get("record_status"),
            "eligibility_status": item.get("eligibility", {}).get("status"),
            "fraud_risk": item.get("verification", {}).get("fraud_risk", {}).get("level"),
        }
        for item in workflow_result.get("opportunities", [])
        if (
            item.get("record_status") == "needs_human_review"
            or item.get("eligibility", {}).get("status") == "needs_review"
            or item.get("verification", {}).get("fraud_risk", {}).get("level") == "elevated_review"
        )
    )
    return {
        "workflow_id": workflow_id,
        "workflow_status": workflow_status,
        "workflow_result": workflow_result,
        "discovery_plan": workflow_result.get("plan"),
        "discovery_candidates": workflow_result.get("discovery_candidates", []),
        "resolved_opportunities": workflow_result.get("opportunities", []),
        "retrieved_documents": workflow_result.get("retrieved_documents", []),
        "extracted_opportunities": workflow_result.get("opportunities", []),
        "verification_reports": [item.get("verification", {})
                                 for item in workflow_result.get("opportunities", [])],
        "eligibility_assessments": [item.get("eligibility", {})
                                    for item in workflow_result.get("opportunities", [])],
        "rankings": [item.get("ranking", {})
                     for item in workflow_result.get("opportunities", [])],
        "errors": errors,
        "review_queue": review_queue,
        "agent_runs": agent_runs,
        "created_at": state.get("created_at") or datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

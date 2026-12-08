from datetime import datetime, timezone
from uuid import uuid4

from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

from app.graph.agentic_nodes import (
    finalize_node,
    plan_node,
    process_node,
    reflect_node,
    reformulate_node,
    route_after_reflect,
    route_after_reformulate,
    search_node,
)
from app.graph.state import DiscoveryState, NexoraWorkflowState
from app.graph.nodes import discovery_node, supervisor_node


def build_discovery_graph(checkpointer=None):
    workflow = StateGraph(DiscoveryState)
    workflow.add_node("discovery", discovery_node)
    workflow.add_edge(START, "discovery")
    workflow.add_edge("discovery", END)
    return workflow.compile(checkpointer=checkpointer)


def build_agentic_workflow_graph(checkpointer=None):
    """Build the multi-node cyclic agentic discovery & processing LangGraph."""
    workflow = StateGraph(NexoraWorkflowState)
    workflow.add_node("plan", plan_node)
    workflow.add_node("search", search_node)
    workflow.add_node("process", process_node)
    workflow.add_node("reflect", reflect_node)
    workflow.add_node("reformulate", reformulate_node)
    workflow.add_node("finalize", finalize_node)

    workflow.add_edge(START, "plan")
    workflow.add_edge("plan", "search")
    workflow.add_edge("search", "process")
    workflow.add_edge("process", "reflect")
    workflow.add_conditional_edges(
        "reflect",
        route_after_reflect,
        {"reformulate": "reformulate", "finalize": "finalize"},
    )
    workflow.add_conditional_edges(
        "reformulate",
        route_after_reformulate,
        {"search": "search", "finalize": "finalize"},
    )
    workflow.add_edge("finalize", END)
    return workflow.compile(checkpointer=checkpointer)


def build_supervisor_graph(checkpointer=None):
    workflow = StateGraph(NexoraWorkflowState)
    workflow.add_node("supervisor", supervisor_node)
    workflow.add_edge(START, "supervisor")
    workflow.add_edge("supervisor", END)
    return workflow.compile(checkpointer=checkpointer)


discovery_graph = build_discovery_graph()
supervisor_graph = build_agentic_workflow_graph()


def run_discovery_workflow(user_request, allow_cloud_processing=False):
    now = datetime.now(timezone.utc).isoformat()
    workflow_id = str(uuid4())
    graph = build_discovery_graph(checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": workflow_id}}
    return graph.invoke({
        "workflow_id": workflow_id,
        "user_request": user_request,
        "allow_cloud_processing": allow_cloud_processing,
        "workflow_status": "running",
        "agent_runs": [],
        "created_at": now,
        "updated_at": now,
    }, config=config)


def run_supervised_workflow(user_request, candidate_profile=None, max_results=5,
                            workflow_runner=None, allow_cloud_processing=False):
    now = datetime.now(timezone.utc).isoformat()
    invoke_state = {
        "workflow_id": str(uuid4()),
        "user_request": user_request,
        "allow_cloud_processing": allow_cloud_processing,
        "candidate_profile": candidate_profile,
        "max_results": max_results,
        "workflow_status": "pending",
        "agent_runs": [],
        "peer_messages": [],
        "refinement_hints": [],
        "errors": [],
        "created_at": now,
        "updated_at": now,
    }
    config = {"configurable": {
        "thread_id": invoke_state["workflow_id"],
        "workflow_runner": workflow_runner,
    }}
    if workflow_runner is not None:
        graph = build_supervisor_graph(checkpointer=MemorySaver())
    else:
        graph = build_agentic_workflow_graph(checkpointer=MemorySaver())

    state = graph.invoke(invoke_state, config=config)
    result = state.get("workflow_result", {})
    if not result and state.get("workflow_status") in {"retryable_failure", "terminal_failure"}:
        raise RuntimeError(
            "; ".join(item.get("message", "Workflow failed")
                       for item in state.get("errors", []))
            or "The supervised internship workflow failed."
        )
    return {
        **result,
        "workflow_id": state.get("workflow_id"),
        "workflow_status": state.get("workflow_status", "terminal_failure"),
        "agent_runs": state.get("agent_runs", []),
    }

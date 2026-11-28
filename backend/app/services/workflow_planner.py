"""Run the discovery-planning agent and construct source-targeted queries."""

import os
from app.agents.discovery_agent import DiscoveryAgent
from app.agents.registry import get_agent_profile
from app.services.agent_runtime import create_agent_task, run_agent_task
from app.services.source_adapters import build_source_queries


MAX_SEARCH_QUERIES = 18


def plan_discovery(user_request, workflow_id, parent_task_id=None,
                   allow_cloud_processing=False):
    profile = get_agent_profile("discovery_planner")
    task = create_agent_task(
        "discovery_planner",
        workflow_id,
        {
            "user_request": user_request,
            "allow_cloud_processing": allow_cloud_processing,
        },
        parent_task_id=parent_task_id,
        privacy_classification="user_provided",
        allow_cloud_processing=allow_cloud_processing,
    )
    result = run_agent_task(
        task,
        lambda payload: DiscoveryAgent().execute(
            payload["user_request"],
            timeout_seconds=profile.timeout_seconds,
            max_output_tokens=profile.max_output_tokens,
            allowed_providers=profile.allowed_providers,
            allow_cloud_processing=payload.get("allow_cloud_processing", False),
        ),
    )
    if result.status != "succeeded":
        raise RuntimeError("Discovery planning agent did not return a valid plan.")

    plan = result.structured_output
    intent = " ".join((user_request, *plan.get("keywords", [])[:5]))
    source_queries = build_source_queries(intent)
    
    # Feature flag: NEXORA_DISCOVERY_V2 (defaults to False for safe legacy fallback)
    discovery_v2 = os.getenv("NEXORA_DISCOVERY_V2", "false").lower() == "true"
    if discovery_v2:
        try:
            from app.services.search_backends.ats_backend import AtsFeedBackend
            ats_backend = AtsFeedBackend()
            ats_results = ats_backend.search(intent, max_results=5)
            for res in ats_results:
                source_queries.append({
                    "adapter": "ats_feed",
                    "query": res["title"],
                    "url": res["url"],
                })
        except Exception:
            pass

    planned_queries = [
        {"query": query, "search_type": "text", "adapter": "planner"}
        for query in plan.get("search_queries", [])[:4]
    ]
    queries = (planned_queries + source_queries)[:MAX_SEARCH_QUERIES]
    if not queries:
        raise ValueError("Discovery plan did not produce any search queries")
    return plan, source_queries, queries, result.model_dump(mode="json")

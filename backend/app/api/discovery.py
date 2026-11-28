"""Discovery planning and workflow execution endpoints."""

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.graph.workflow import run_discovery_workflow, run_supervised_workflow
from app.schemas.workflow import DiscoveryRunRequest

logger = logging.getLogger("nexora.api.discovery")

router = APIRouter(prefix="/api", tags=["discovery"])


class DiscoveryRequest(BaseModel):
    user_request: str = Field(min_length=10, max_length=3000)
    allow_cloud_processing: bool = False


@router.post("/discovery/plan")
def discovery_plan(request: DiscoveryRequest):
    try:
        result = run_discovery_workflow(
            request.user_request,
            allow_cloud_processing=request.allow_cloud_processing,
        )
        if result.get("error"):
            raise HTTPException(status_code=502, detail="Discovery planning failed.")
        return {
            "agent": "NEXORA Discovery Agent",
            "status": "completed",
            "plan": result["plan"],
        }
    except HTTPException:
        raise
    except Exception as error:
        logger.exception("Discovery planning failed")
        raise HTTPException(
            status_code=502,
            detail="Discovery planning failed. Check server logs for details.",
        ) from error


@router.post("/workflow/run")
def run_internship_workflow(request: DiscoveryRunRequest):
    try:
        profile = (
            request.candidate_profile.model_dump()
            if request.candidate_profile
            else None
        )
        return run_supervised_workflow(
            user_request=request.user_request,
            candidate_profile=profile,
            max_results=request.max_results,
            allow_cloud_processing=request.allow_cloud_processing,
        )
    except Exception as error:
        logger.exception("Discovery workflow failed")
        raise HTTPException(
            status_code=502,
            detail="Discovery workflow failed. Check server logs for details.",
        ) from error


from fastapi import FastAPI, HTTPException
import hmac
import ipaddress
import logging
import os

from fastapi import Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse

from app.graph.workflow import run_discovery_workflow, run_supervised_workflow
from app.services.llm_service import check_llm_connection
from app.schemas.workflow import (
    CreateApplicationRequest,
    DiscoveryRunRequest,
    UpdateApplicationRequest,
)
from app.services.internship_workflow_service import InternshipWorkflow
from app.services.opportunity_store import LocalOpportunityStore
from app.graph.application_workflow import run_application_preparation
from app.schemas.application import (
    ApprovalRequest, CandidateFactsUpdate, FormPreviewRequest, PreparationRequest,
    SubmissionRequest,
)
from app.services.application_approval_service import ApplicationApprovalService
from app.services.application_submission_service import ApplicationSubmissionService
from app.agents.application_tracking_agent import ApplicationTrackingAgent
from app.services.application_workflow_service import ApplicationWorkflowService
from app.services.candidate_profile_service import CandidateProfileService
from app.services.browser_execution_service import BrowserExecutionService
from app.services.form_mapping_service import FormMappingService
from app.services.form_understanding_service import FormUnderstandingService
from app.services.portal_adapter_registry import PortalAdapterRegistry
from app.services.portal_policy_service import PortalPolicyService


logger = logging.getLogger("nexora.api")
application_portal_adapters = PortalAdapterRegistry()
application_portal_policy = PortalPolicyService()


app = FastAPI(
    title="NEXORA AI",
    description="Local-first Agentic Internship Intelligence Platform",
    version="0.1.0"
)


@app.middleware("http")
async def protect_api_routes(request: Request, call_next):
    if not request.url.path.startswith("/api/"):
        return await call_next(request)

    configured_token = os.getenv("NEXORA_API_TOKEN", "").strip()
    if configured_token:
        scheme, _, supplied_token = request.headers.get(
            "authorization", ""
        ).partition(" ")
        if (
            scheme.casefold() != "bearer"
            or not hmac.compare_digest(supplied_token.strip(), configured_token)
        ):
            return JSONResponse(
                {"detail": "A valid bearer token is required."},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
    else:
        client_host = request.client.host if request.client else ""
        try:
            loopback = ipaddress.ip_address(client_host).is_loopback
        except ValueError:
            loopback = False
        if not loopback:
            return JSONResponse(
                {"detail": "API access is restricted to loopback without NEXORA_API_TOKEN."},
                status_code=403,
            )

    return await call_next(request)


configured_cors_origins = os.getenv(
    "NEXORA_CORS_ORIGINS",
    "http://127.0.0.1:5173,http://localhost:5173",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in configured_cors_origins.split(",") if origin.strip()],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


class DiscoveryRequest(BaseModel):

    user_request: str = Field(
        min_length=10,
        max_length=3000
    )
    allow_cloud_processing: bool = False


@app.get("/")
def root():

    return {
        "application": "NEXORA AI",
        "status": "running",
        "version": "0.1.0"
    }


@app.get("/health")
def health():

    return {"status": "healthy"}


@app.get("/health/ollama")
def ollama_health():

    result = check_llm_connection()

    if not result["connected"] or not result["model_available"]:
        raise HTTPException(status_code=503, detail=result)

    return result


@app.post("/api/discovery/plan")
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
            "plan": result["plan"]
        }

    except HTTPException:
        raise

    except Exception as error:
        logger.exception("Discovery planning failed")
        raise HTTPException(
            status_code=502,
            detail="Discovery planning failed. Check server logs for details.",
        ) from error


@app.post("/api/workflow/run")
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
            workflow_runner=InternshipWorkflow().run,
        )
    except Exception as error:
        logger.exception("Discovery workflow failed")
        raise HTTPException(
            status_code=502,
            detail="Discovery workflow failed. Check server logs for details.",
        ) from error


@app.get("/api/opportunities")
def list_opportunities(limit: int = 50, offset: int = 0):
    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(status_code=422, detail="Invalid pagination values")
    return {
        "opportunities": LocalOpportunityStore().list_opportunities(limit, offset),
        "limit": limit,
        "offset": offset,
    }


@app.get("/api/opportunities/{opportunity_id}")
def get_opportunity(opportunity_id: str):
    opportunity = LocalOpportunityStore().get_opportunity(opportunity_id)
    if opportunity is None:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    return opportunity


@app.get("/api/opportunities/{opportunity_id}/application-checklist")
def application_checklist(opportunity_id: str):
    opportunity = LocalOpportunityStore().get_opportunity(opportunity_id)
    if opportunity is None:
        raise HTTPException(status_code=404, detail="Opportunity not found")

    extraction = opportunity.get("extraction", {})
    return {
        "opportunity_id": opportunity_id,
        "application_url": extraction.get("application_url"),
        "vacancy_source_url": opportunity.get("source", {}).get("url"),
        "application_url_confirmed": bool(extraction.get("application_url")),
        "source_stated_application_method": extraction.get("application_method"),
        "source_stated_eligibility": extraction.get("eligibility_summary"),
        "eligibility_status": opportunity.get("eligibility", {}).get(
            "status", "needs_review"
        ),
        "recommended_user_checks": [
            "Confirm the vacancy is still open on the source page.",
            "Review eligibility and application instructions before submitting.",
            "Prepare your resume and any materials requested by the employer.",
        ],
        "automated_submission": False,
    }


@app.get("/api/applications")
def list_applications(limit: int = 50, offset: int = 0):
    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(status_code=422, detail="Invalid pagination values")
    return {
        "applications": LocalOpportunityStore().list_applications(limit, offset),
        "limit": limit,
        "offset": offset,
    }


@app.post("/api/applications", status_code=201)
def create_application(request: CreateApplicationRequest):
    try:
        return LocalOpportunityStore().create_application(
            request.opportunity_id, request.notes
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@app.patch("/api/applications/{application_id}")
def update_application(application_id: str, request: UpdateApplicationRequest):
    try:
        return LocalOpportunityStore().update_application(
            application_id, request.status, request.note
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.get("/api/candidate-facts")
def list_candidate_facts():
    return {"facts": CandidateProfileService(LocalOpportunityStore()).list_facts()}


@app.put("/api/candidate-facts")
def update_candidate_facts(request: CandidateFactsUpdate):
    service = CandidateProfileService(LocalOpportunityStore())
    return {"facts": service.update_facts(request.facts)}


@app.post("/api/applications/prepare")
def prepare_application(request: PreparationRequest):
    store = LocalOpportunityStore()
    state = run_application_preparation(
        request.application_id,
        service=ApplicationWorkflowService(store=store),
        application_questions=request.application_questions,
    )
    if state.get("status") != "prepared":
        category = state.get("error_category", "preparation_failed")
        if category == "record_not_found":
            raise HTTPException(status_code=404, detail="Application or opportunity not found")
        raise HTTPException(status_code=422, detail="Application preparation could not be completed.")
    return state["preparation"]


@app.get("/api/applications/{application_id}/preparation")
def get_application_preparation(application_id: str):
    try:
        return ApplicationTrackingAgent(LocalOpportunityStore()).track(application_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@app.post("/api/applications/{application_id}/form-preview")
def preview_application_form(application_id: str, request: FormPreviewRequest):
    store = LocalOpportunityStore()
    if not store.get_application(application_id):
        raise HTTPException(status_code=404, detail="Application not found")
    try:
        raw = BrowserExecutionService(
            registry=application_portal_adapters,
            policy_service=application_portal_policy,
        ).inspect_form(request.adapter_name, str(request.application_url))
        fields = FormUnderstandingService().understand(raw.get("fields", []))
        mappings = FormMappingService().map_fields(
            fields, store.list_candidate_facts(verified_only=True)
        )
        return {"application_url": str(request.application_url), "fields": fields, "mappings": mappings}
    except LookupError as error:
        raise HTTPException(status_code=501, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/applications/{application_id}/approve")
def approve_application(application_id: str, request: ApprovalRequest):
    if not request.explicit_confirmation:
        raise HTTPException(status_code=400, detail="Explicit application-specific confirmation is required.")
    try:
        return ApplicationApprovalService(LocalOpportunityStore()).approve(
            application_id, request.preparation_id, request.payload_digest,
            explicit_confirmation=request.explicit_confirmation,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.post("/api/applications/{application_id}/request-approval")
def request_application_approval(application_id: str, request: ApprovalRequest):
    if not request.explicit_confirmation:
        raise HTTPException(status_code=400, detail="Explicit confirmation is required to place this application in the approval queue.")
    try:
        return ApplicationApprovalService(LocalOpportunityStore()).enqueue(
            application_id, request.preparation_id, request.payload_digest,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.post("/api/applications/{application_id}/submit")
def submit_application(application_id: str, request: SubmissionRequest):
    if not request.final_confirmation:
        raise HTTPException(status_code=400, detail="Final per-application submission confirmation is required.")
    try:
        return ApplicationSubmissionService(
            store=LocalOpportunityStore(), registry=application_portal_adapters,
            policy_service=application_portal_policy,
        ).submit(application_id, request.preparation_id, request.adapter_name,
                 str(request.application_url), final_confirmation=request.final_confirmation)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=501, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


from app.services.run_report_service import RunReportService, sanitize_log_message
from app.services.quota_governor import QuotaGovernor

run_report_service = RunReportService()
quota_governor = QuotaGovernor()


@app.get("/api/runs/{run_id}")
def get_run_report(run_id: str):
    report = run_report_service.get_run_report(run_id)
    if report.get("status") == "not_found" and not report.get("total_calls"):
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    return report


@app.get("/api/system/quota-status")
def get_quota_status():
    limits = quota_governor._limits.get("gemini") if hasattr(quota_governor, "_limits") else None
    return {
        "status": "operational",
        "cloud_enabled": bool(os.getenv("GEMINI_API_KEY")),
        "limits": {
            "gemini": {
                "rpm": getattr(limits, "rpm", 15) if limits else 15,
                "tpm": getattr(limits, "tpm", 1000000) if limits else 1000000,
                "rpd": getattr(limits, "rpd", 1500) if limits else 1500,
            }
        },
    }



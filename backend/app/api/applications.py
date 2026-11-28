"""Application tracking, notifications, candidate facts, preparation, and submission endpoints."""

from fastapi import APIRouter, HTTPException

from app.agents.application_tracking_agent import ApplicationTrackingAgent
from app.api.dependencies import (
    application_portal_adapters,
    application_portal_policy,
    get_store,
)
from app.graph.application_workflow import run_application_preparation
from app.schemas.application import (
    ApprovalRequest,
    CandidateFactsUpdate,
    FormPreviewRequest,
    PreparationRequest,
    SubmissionRequest,
)
from app.schemas.workflow import CreateApplicationRequest, UpdateApplicationRequest
from app.services.application_approval_service import ApplicationApprovalService
from app.services.application_submission_service import ApplicationSubmissionService
from app.services.application_workflow_service import ApplicationWorkflowService
from app.services.browser_execution_service import BrowserExecutionService
from app.services.candidate_profile_service import CandidateProfileService
from app.services.form_mapping_service import FormMappingService
from app.services.form_understanding_service import FormUnderstandingService

router = APIRouter(prefix="/api", tags=["applications"])


@router.get("/applications")
def list_applications(limit: int = 50, offset: int = 0):
    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(status_code=422, detail="Invalid pagination values")
    return {
        "applications": get_store().list_applications(limit, offset),
        "limit": limit,
        "offset": offset,
    }


@router.get("/notifications")
def list_notifications(limit: int = 20, unread_only: bool = False):
    try:
        items = get_store().list_application_notifications(
            limit=limit, unread_only=unread_only
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {
        "notifications": items,
        "unread_count": sum(item["read_at"] is None for item in items),
    }


@router.patch("/notifications/{notification_id}/read")
def mark_notification_read(notification_id: str):
    notification = get_store().mark_application_notification_read(notification_id)
    if notification is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return notification


@router.post("/applications", status_code=201)
def create_application(request: CreateApplicationRequest):
    try:
        return get_store().create_application(request.opportunity_id, request.notes)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.patch("/applications/{application_id}")
def update_application(application_id: str, request: UpdateApplicationRequest):
    try:
        return get_store().update_application(
            application_id, request.status, request.note
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/candidate-facts")
def list_candidate_facts():
    return {"facts": CandidateProfileService(get_store()).list_facts()}


@router.put("/candidate-facts")
def update_candidate_facts(request: CandidateFactsUpdate):
    service = CandidateProfileService(get_store())
    return {"facts": service.update_facts(request.facts)}


@router.post("/applications/prepare")
def prepare_application(request: PreparationRequest):
    store = get_store()
    state = run_application_preparation(
        request.application_id,
        service=ApplicationWorkflowService(store=store),
        application_questions=request.application_questions,
    )
    if state.get("status") != "prepared":
        category = state.get("error_category", "preparation_failed")
        if category == "record_not_found":
            raise HTTPException(
                status_code=404, detail="Application or opportunity not found"
            )
        raise HTTPException(
            status_code=422,
            detail="Application preparation could not be completed.",
        )
    return state["preparation"]


@router.get("/applications/{application_id}/preparation")
def get_application_preparation(application_id: str):
    try:
        return ApplicationTrackingAgent(get_store()).track(application_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/applications/{application_id}/form-preview")
def preview_application_form(application_id: str, request: FormPreviewRequest):
    store = get_store()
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
        return {
            "application_url": str(request.application_url),
            "fields": fields,
            "mappings": mappings,
        }
    except LookupError as error:
        raise HTTPException(status_code=501, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/applications/{application_id}/approve")
def approve_application(application_id: str, request: ApprovalRequest):
    if not request.explicit_confirmation:
        raise HTTPException(
            status_code=400,
            detail="Explicit application-specific confirmation is required.",
        )
    try:
        return ApplicationApprovalService(get_store()).approve(
            application_id,
            request.preparation_id,
            request.payload_digest,
            explicit_confirmation=request.explicit_confirmation,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/applications/{application_id}/request-approval")
def request_application_approval(application_id: str, request: ApprovalRequest):
    if not request.explicit_confirmation:
        raise HTTPException(
            status_code=400,
            detail="Explicit confirmation is required to place this application in the approval queue.",
        )
    try:
        return ApplicationApprovalService(get_store()).enqueue(
            application_id,
            request.preparation_id,
            request.payload_digest,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/applications/{application_id}/submit")
def submit_application(application_id: str, request: SubmissionRequest):
    if not request.final_confirmation:
        raise HTTPException(
            status_code=400,
            detail="Final per-application submission confirmation is required.",
        )
    try:
        return ApplicationSubmissionService(
            store=get_store(),
            registry=application_portal_adapters,
            policy_service=application_portal_policy,
        ).submit(
            application_id,
            request.preparation_id,
            request.adapter_name,
            str(request.application_url),
            final_confirmation=request.final_confirmation,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=501, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


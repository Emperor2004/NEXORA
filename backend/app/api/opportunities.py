"""Opportunity listing, detail, and application checklist endpoints."""

from fastapi import APIRouter, HTTPException

from app.api.dependencies import get_store

router = APIRouter(prefix="/api", tags=["opportunities"])


@router.get("/opportunities")
def list_opportunities(limit: int = 50, offset: int = 0):
    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(status_code=422, detail="Invalid pagination values")
    return {
        "opportunities": get_store().list_opportunities(limit, offset),
        "limit": limit,
        "offset": offset,
    }


@router.get("/opportunities/{opportunity_id}")
def get_opportunity(opportunity_id: str):
    opportunity = get_store().get_opportunity(opportunity_id)
    if opportunity is None:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    return opportunity


@router.get("/opportunities/{opportunity_id}/application-checklist")
def application_checklist(opportunity_id: str):
    opportunity = get_store().get_opportunity(opportunity_id)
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


"""System observability, run reports, and quota status endpoints."""

import os

from fastapi import APIRouter, HTTPException

from app.api.dependencies import get_store
from app.services.quota_governor import get_process_governor
from app.services.run_report_service import RunReportService

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/runs/{run_id}")
def get_run_report(run_id: str):
    report = RunReportService(store=get_store()).get_run_report(run_id)
    if report.get("status") == "not_found" and not report.get("total_calls"):
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    return report


@router.get("/system/quota-status")
def get_quota_status():
    governor = get_process_governor(store=get_store())
    gemini_models = {
        model: {"rpm": lim.rpm, "tpm": lim.tpm, "rpd": lim.rpd}
        for (prov, model), lim in governor.limits.items()
        if prov == "gemini"
    }
    first_gemini = next(iter(gemini_models.values()), None)
    limits_configured = bool(
        first_gemini
        and first_gemini["rpm"] > 0
        and first_gemini["tpm"] > 0
        and first_gemini["rpd"] > 0
    )
    has_key = bool(os.getenv("GEMINI_API_KEY", "").strip())
    return {
        "status": "operational",
        "cloud_enabled": has_key and limits_configured,
        "gemini_key_configured": has_key,
        "limits_configured": limits_configured,
        "models": gemini_models,
        "limits": {
            "gemini": first_gemini or {"rpm": 0, "tpm": 0, "rpd": 0},
        },
    }


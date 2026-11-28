"""Health and root diagnostic endpoints."""

from fastapi import APIRouter, HTTPException

from app.services.llm_service import check_llm_connection

router = APIRouter(tags=["health"])


@router.get("/")
def root():
    return {
        "application": "NEXORA AI",
        "status": "running",
        "version": "0.1.0",
    }


@router.get("/health")
def health():
    return {"status": "healthy"}


@router.get("/health/ollama")
def ollama_health():
    import app.main as main_mod
    checker = getattr(main_mod, "check_llm_connection", check_llm_connection)
    result = checker()
    if not result["connected"] or not result["model_available"]:
        raise HTTPException(status_code=503, detail=result)
    return result


"""NEXORA FastAPI application entrypoint."""

import hmac
import ipaddress
import logging
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from app.api import applications, discovery, health, opportunities, system
from app.api.dependencies import application_portal_adapters, application_portal_policy
from app.services.llm_service import check_llm_connection

ollama_health = health.ollama_health

logger = logging.getLogger("nexora.api")

app = FastAPI(
    title="NEXORA AI",
    description="Local-first Agentic Internship Intelligence Platform",
    version="0.1.0",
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
    allow_origins=[
        origin.strip()
        for origin in configured_cors_origins.split(",")
        if origin.strip()
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(health.router)
app.include_router(discovery.router)
app.include_router(opportunities.router)
app.include_router(applications.router)
app.include_router(system.router)

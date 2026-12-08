# NEXORA

NEXORA is a local-first, evidence-gated internship discovery and application intelligence platform. It searches public sources, retrieves vacancy pages with SSRF/rebinding defenses, extracts structured details with source quotes, evaluates verification risk signals and conservative eligibility, ranks opportunities, and manages approval-gated applications through a React + TypeScript web interface.

> **Status: local full-stack MVP / prototype.** Modular FastAPI backend, React/TypeScript frontend, SQLite persistence with versioned migrations, LLM quota governor, and offline regression suites are implemented. Search coverage, live-source extraction accuracy (pending a human-labeled gold set), and production hosting/security are not established.

---

## Core Principles

- **Evidence before inference.** Extracted fields carry verbatim source quotes; missing or conflicting facts remain unknown or flagged for review.
- **Deterministic first, LLM last.** Prefer structured metadata (JSON-LD, ATS feeds) and deterministic heuristics before invoking local or cloud models.
- **Privacy by design.** Candidate profile data (`CANDIDATE_PROFILE`) is strictly blocked from cloud LLM providers at the policy, router, and service layers.
- **Budget-aware & zero recurring cost.** Cloud calls are governed by token-bucket RPM/TPM/RPD limits and circuit breakers; unconfigured limits disable cloud calls by default and fall back to local Ollama or `needs_review`.
- **Signals, not verdicts.** Verification cues explain why a listing needs attention without declaring authenticity or fraud.
- **Human-in-the-loop control.** Applications require explicit per-application review and approval before any registered portal adapter can submit.
- **Respect access rules.** Polite fetching respects `robots.txt`, host rate limits, and size bounds; NEXORA never solves CAPTCHAs or bypasses login/anti-bot controls.

---

## Capabilities

- **Multi-source discovery & 12-agent peer-collaborative LangGraph**: Bounded cyclic orchestration (`plan → search → process → reflect → reformulate ↺ search → finalize`) across 12 registered specialist agents (`workflow_supervisor`, `candidate_profile`, `discovery_planner`, `multi_source_discovery`, `source_resolution`, `document_retrieval`, `opportunity_extractor`, `verification_fraud_risk`, `eligibility_assessment`, `ranking_recommendation`, `application_preparation`, `application_tracking`) connected via a typed, privacy-aware peer-to-peer message bus (`agent_bus.py`) with `handoff` and `request_refinement` critiques across university/research portals, government/NIC portals, ATS boards (Greenhouse, Lever, Ashby, Workable), employer career pages, and public job boards (Internshala, Indeed, Unstop, Naukri/Foundit, Wellfound, LinkedIn).
- **Employer & vacancy cross-check**: Bounded public-search corroboration retaining up to 5 HTTPS leads labeled as unverified search snippets.
- **Bounded HTML/PDF retrieval & extraction**: Size-capped, IP-pinned fetching, JSON-LD `JobPosting` parsing, regex/DOM heuristics, and evidence validation.
- **Verification & risk scoring**: Domain alignment, fee-request detection, off-platform push detection (WhatsApp/Telegram), free-email contact flags, deadline freshness, and JSON-LD vs. visible text mismatch checks.
- **Conservative eligibility & explainable ranking**: Tri-state requirement checks (`met`, `not_met`, `unknown`) and configurable multi-factor ranking (`models/registry/ranking_weights.yaml`).
- **Application preparation & tracking**: Local SQLite persistence (migrations `v1`–`v8`), confirmed candidate facts store, tailored document/form previews, digest-bound approval, and confirmed-submission notifications.
- **Modular web interface**: React 19 + TypeScript + TanStack Query UI with Overview, Discover, Opportunities (with live search & verification filters), Applications, Application Preparation, and Settings (API token, live Quota Governor status, Run Report inspector).

---

## Architecture

```text
frontend/
  index.html                 Google Fonts (Manrope, DM Sans, DM Mono) & app mount
  src/
    lib/api-client.ts        Typed fetch wrapper with in-memory bearer token
    types.ts                 Shared API & UI TypeScript contracts
    ui/
      App.tsx                Route orchestration & notification polling
      App.test.tsx           Route navigation, visibility & banner event tests
      styles/                Layered CSS design system (@layer tokens, base, components)
      components/            Layout shell, StatCard, OpportunityList, State views
      pages/                 Dashboard, Discover, Opportunities, Applications,
                             ApplicationPreparation, Settings

backend/
  app/
    main.py                  FastAPI app, loopback/bearer auth middleware, CORS
    api/                     Modular APIRouter endpoints:
      dependencies.py        Cached LocalOpportunityStore & portal policy singletons
      health.py              Root & health diagnostics
      discovery.py           Discovery planning & supervised workflow routes
      opportunities.py       Opportunity library & application checklist routes
      applications.py        Tracking, notifications, candidate facts, prep & submit
      system.py              Run reports & live Quota Governor status
    agents/                  12-agent registry (`registry.py`) & specialist agent classes
    graph/                   Cyclic agentic LangGraph (`agentic_nodes.py`, `nodes.py`, `state.py`, `workflow.py`) & application prep graph
    schemas/                 Pydantic request/response, extraction & `AgentPeerMessage` contracts
    services/                Peer message bus (`agent_bus.py`), LLM policy/router/governor,
                             extraction cascade, ATS adapters, polite fetcher, verification
                             signals, eligibility, ranking, SQLite store & migrations (003–008)

models/                      Provider/agent/routing registries, prompts, eval cases
scripts/                     Setup, dev server launch/stop, model & quality scripts
data/seeds/                  Curated employer ATS seed registry
```

See [docs/modular-architecture.md](docs/modular-architecture.md) and [docs/NEXORA_UPGRADE_PLAN.md](docs/NEXORA_UPGRADE_PLAN.md) for detailed design specifications and [docs/upgrade-log.md](docs/upgrade-log.md) for implementation history.

---

## Quick Start (Local Development)

> **Security notice:** NEXORA is a local development application without TLS, multi-user accounts, or production rate limiting. Keep the API bound to `127.0.0.1` unless placed behind a separately secured reverse proxy.

### 1. Prerequisites & Setup

From the repository root in Windows PowerShell (Python 3.11+, Node.js 20+, npm):

```powershell
.\scripts\setup\check-prerequisites.ps1
.\scripts\setup\setup-backend.ps1
.\scripts\setup\setup-frontend.ps1
```

If PowerShell blocks local scripts, run `Set-ExecutionPolicy -Scope Process Bypass` for the current session.

### 2. Configure Providers & Quotas

Copy the environment template once:

```powershell
Copy-Item backend\.env.example backend\.env
```

- **Local inference (Ollama, optional):** Install [Ollama](https://ollama.com/download), start `ollama serve`, and pull the default model (`ollama pull qwen2.5:3b`). Verify at `http://127.0.0.1:8000/health/ollama`.
- **Cloud inference (Gemini, optional):** Set `GEMINI_API_KEY` in `backend\.env` **and** populate your verified AI Studio RPM/TPM/RPD caps in [models/registry/gemini_limits.yaml](models/registry/gemini_limits.yaml). When limits remain `null` or unconfigured, the Quota Governor disables cloud calls by default.

### 3. Start the Full-Stack Application

From the repository root:

```powershell
.\scripts\dev\start-nexora.ps1
```

- **Frontend UI:** [http://127.0.0.1:5173](http://127.0.0.1:5173)
- **Backend API & Swagger Docs:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **Health Check:** [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)

Stop both servers cleanly with:

```powershell
.\scripts\dev\stop-nexora.ps1
```

You can also start services individually via `scripts\dev\start-backend.ps1` and `scripts\dev\start-frontend.ps1`.

---

## Configuration Reference

Configure `backend/.env` (never commit `.env` files or secrets):

| Variable | Purpose | Default |
| --- | --- | --- |
| `LLM_PRIMARY_PROVIDER` | Primary inference provider | `gemini` |
| `LLM_FALLBACK_PROVIDER` | Fallback inference provider | `ollama` |
| `GEMINI_API_KEY` | Google Gemini API key (backend only) | unset |
| `GEMINI_MODEL` | Gemini model identifier | `gemini-3.8-flash` |
| `NEXORA_GEMINI_LIMITS` | Path to Gemini RPM/TPM/RPD YAML file | `models/registry/gemini_limits.yaml` |
| `OLLAMA_MODEL` | Local Ollama model name | `qwen2.5:3b` |
| `OLLAMA_NUM_CTX` | Local context window size | `2048` |
| `OLLAMA_NUM_BATCH` | Local inference batch size | `128` |
| `OLLAMA_MAX_CONCURRENCY` | Max concurrent local model calls | `1` |
| `OLLAMA_KEEP_ALIVE` | Model unload behavior (`0` unloads after request) | `0` |
| `NEXORA_LOCAL_PROFILE_LLM` | Allow `CANDIDATE_PROFILE` in local Ollama prompts | `true` |
| `NEXORA_API_TOKEN` | Optional bearer token for `/api/*` (loopback-only when unset) | unset |
| `NEXORA_CORS_ORIGINS` | Comma-separated allowed frontend origins | `http://127.0.0.1:5173,http://localhost:5173` |
| `NEXORA_DB_PATH` | Custom SQLite database file path | `backend/data/nexora.sqlite3` |
| `NEXORA_APPLICATION_PORTAL_POLICIES` | JSON map of explicitly permitted portal hosts & actions | `{}` |
| `NEXORA_ATS_ADAPTERS` | Comma-separated enabled ATS adapters | empty |
| `NEXORA_LLM_FACADE` | Route LLM calls through `LlmRouter` & ledger | `true` |
| `NEXORA_SKIP_LLM_NON_VACANCY` | Skip LLM calls on non-vacancy pages | `true` |

---

## API Overview

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/` | Service banner and version |
| `GET` | `/health` | API liveness check |
| `GET` | `/health/ollama` | Local Ollama connection & model availability |
| `POST` | `/api/discovery/plan` | Generate a structured discovery query plan |
| `POST` | `/api/workflow/run` | Run bounded discovery, extraction, verification, and ranking (1–10 results) |
| `GET` | `/api/opportunities` | List persisted opportunities (`limit`, `offset`) |
| `GET` | `/api/opportunities/{id}` | Get full opportunity details, evidence, and verification signals |
| `GET` | `/api/opportunities/{id}/application-checklist` | Get source-stated application instructions and user checks |
| `GET` | `/api/applications` | List tracked applications |
| `POST` | `/api/applications` | Start tracking an opportunity |
| `PATCH` | `/api/applications/{id}` | Update application status (excluding `submitted`) |
| `GET` | `/api/applications/{id}/preparation` | Retrieve prepared materials, form mappings, and submission attempts |
| `POST` | `/api/applications/prepare` | Generate tailored resume, cover letter, and answers from confirmed facts |
| `POST` | `/api/applications/{id}/form-preview` | Inspect and map a portal form via an allowed adapter |
| `POST` | `/api/applications/{id}/request-approval` | Queue a prepared revision for approval |
| `POST` | `/api/applications/{id}/approve` | Approve a specific preparation revision digest |
| `POST` | `/api/applications/{id}/submit` | Submit via a registered, policy-permitted adapter after approval |
| `GET` | `/api/candidate-facts` | List locally stored candidate facts |
| `PUT` | `/api/candidate-facts` | Save or confirm candidate facts |
| `GET` | `/api/notifications` | List local confirmed-submission notifications |
| `PATCH` | `/api/notifications/{id}/read` | Mark a notification as read |
| `GET` | `/api/runs/{run_id}` | Inspect LLM ledger and source stats for a run |
| `GET` | `/api/system/quota-status` | Check cloud availability and active Quota Governor limits |

---

## Testing & Verification

All default tests run **offline** using recorded fixtures and fakes without live network or LLM calls:

```powershell
# Full quality gate (backend, frontend build & tests, model config checks)
.\scripts\quality\run-all-tests.ps1

# Backend unit, multi-agent simulation & permutation suite (159 tests)
cd backend; .\.venv\Scripts\python.exe -m unittest discover tests

# Frontend unit & UI event tests (12 tests across 6 files) & production build
cd frontend; npm test -- --run; npm run build
```

For evaluation harness runs (`harness-smoke` or offline `pipeline` mode), see [docs/eval-baseline.md](docs/eval-baseline.md) and `scripts/quality/run-eval.ps1`. Accuracy baselines require at least 60 human-labeled cases under `models/evaluations/gold/`.

---

## Data & Git Hygiene

- Never commit `.env`, API keys, bearer tokens, `.sqlite3` databases, model weights, or generated `data/discovery_runs/` output.
- Keep private candidate profiles out of test fixtures under `backend/tests/fixtures/`.
- **License:** No repository license is currently verified; do not assume redistribution rights until a license file is added.

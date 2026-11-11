# NEXORA

NEXORA is an internship discovery and application research tool with cloud-first
inference and an optional local model provider.
It searches public sources, retrieves vacancy pages, extracts details with
source evidence, assesses eligibility, ranks results, and tracks applications
that a user chooses to manage.

> **Status: local MVP / prototype.** Discovery, evidence validation, initial employer
> verification signals, eligibility/ranking, local persistence, and a React
> interface are implemented. Search coverage, vacancy accuracy, security, and
> production reliability are not established.

## Core principles

- **Evidence before inference.** Missing or unsupported facts remain unknown.
- **Source provenance.** Preserve original posting links and the adapters that
  discovered them.
- **Independent verification.** An official or job-board domain alone does not
  prove an employer or vacancy is authentic.
- **User control.** NEXORA prepares application materials and only submits after explicit approval for that specific preparation.
- **Respect access rules.** Discovery uses public search and bounded page
  retrieval; it does not bypass login, access controls, or anti-bot systems.

## Current capabilities

- Source-targeted discovery for government portals, research institutions,
  universities, company career pages, Internshala, Indeed, Naukri, Foundit,
  Wellfound, and LinkedIn.
- Within-run cross-source deduplication with additional source links retained.
- Bounded HTML/PDF retrieval, structured extraction, and evidence checks.
- Conservative eligibility assessment and explainable ranking.
- Evidence-quoted fraud-risk review cues and separate employer verification
  status. Risk cues are not authenticity verdicts.
- SQLite persistence and manual application status history.
- React/TypeScript pages for discovery, opportunity/source review, and
  application tracking.
- Application preparation from candidate facts explicitly confirmed by the user,
  with document/form previews, application-specific approval, and evidence-backed
  submission tracking. No candidate data is sent to Gemini for this workflow.

The search and extraction coverage is not exhaustive. Platform layouts and
public availability vary. Most listings are not independently corroborated;
review the original announcement before applying.

Automated application portals are **disabled by default**. NEXORA includes
provider-independent adapter interfaces and an isolated optional Playwright
page adapter. A portal must be explicitly registered and configured as
permitting each requested action. NEXORA never stores portal passwords, solves
CAPTCHAs, bypasses sign-in or anti-bot controls, or automatically agrees to
legal declarations. A missing confirmation remains `confirmation_unavailable`,
not `submitted`.

## Architecture

```text
frontend/src/
  lib/                 API client
  ui/components/       Shared opportunity components and query hooks
  ui/pages/            Dashboard, discovery, opportunity, application, settings

backend/app/
  agents/              Agent implementations and registry
  api/                 API package boundary
  graph/               LangGraph state and orchestration
  schemas/             API and agent contracts
  services/            Search, retrieval, extraction, verification, storage
    workflow_planner.py
    workflow_source_resolver.py
    workflow_document_processor.py
    workflow_matching.py
    workflow_result_builder.py
    internship_workflow_service.py  Stable workflow facade

models/                Provider/agent registry, prompts, evaluation fixtures
scripts/               Setup, local development, model and quality commands
backend/tests/fixtures/ Small versioned regression datasets
data/discovery_runs/   Local generated discovery output (ignored by Git)
```

See [docs/modular-architecture.md](docs/modular-architecture.md) for module
responsibilities and change rules. The design proposals and implementation
records are in [NEXORA_AGENTIC_AI_ARCHITECTURE.md](NEXORA_AGENTIC_AI_ARCHITECTURE.md),
[NEXORA_README_MultiSource.md](NEXORA_README_MultiSource.md),
[NEXORA_ROOT_FOLDERS_STRUCTURE.md](NEXORA_ROOT_FOLDERS_STRUCTURE.md), and
the [implementation plan](docs/root-folders-implementation-plan.md).

## Run NEXORA locally

NEXORA currently runs as a local development application. It is not a public
production deployment: it has no production web server, managed database,
account system, TLS termination, or operational monitoring. Keep the API bound
to loopback unless you have put it behind a separately secured deployment.

### 1. Install prerequisites

Use Windows PowerShell from the repository root. Install Python 3.11 or newer,
Node.js 20 or newer, and npm. Install [Ollama](https://ollama.com/download)
only if you want local inference. Check the available tools and create the
project environments:

```powershell
.\scripts\setup\check-prerequisites.ps1
.\scripts\setup\setup-backend.ps1
.\scripts\setup\setup-frontend.ps1
```

The backend setup creates `backend\.venv` and installs the pinned packages.
The frontend setup installs the packages from `frontend\package-lock.json`.
If PowerShell blocks local scripts, use a session-scoped policy, for example
`Set-ExecutionPolicy -Scope Process Bypass`.

### 2. Configure an inference provider

Create the backend environment file once:

```powershell
Copy-Item backend\.env.example backend\.env
```

For local inference, install Ollama, start the service, and pull the configured
model:

```powershell
ollama serve
```

In a second PowerShell window:

```powershell
ollama pull qwen2.5:3b
```

The model needs enough available system memory (GPU memory when using GPU
inference, or RAM when using CPU inference). A successful `ollama list` only
confirms that the model is installed. After startup,
`http://127.0.0.1:8000/health/ollama` returns success only when Ollama is
reachable and the configured model is installed. It does not run inference or
guarantee that the model fits available memory at request time.

Gemini is the configured cloud-first provider for new setups; Ollama is the
optional local fallback. Existing `backend/.env` values are preserved, so an
existing `LLM_PRIMARY_PROVIDER=ollama` remains active until changed. Ollama is
imported and contacted only when a task selects it or its health endpoint is
explicitly called. Local inference defaults to one concurrent request, a
2048-token context, a 128-token batch, and unloading after each request.

In the discovery form, enabling **Allow Gemini to process my search brief**
authorizes sending the brief to Gemini for planning. With that box off, planning
uses the local provider. Public vacancy page text may be sent to Gemini for
extraction. Candidate profile fields are used for local eligibility and
ranking and are never included in LLM prompts, even when search-brief consent
is enabled. Configure a valid `GEMINI_API_KEY`
in `backend\.env` for cloud inference, and do not commit that file.

### 3. Start the application

From the repository root:

```powershell
.\scripts\dev\start-nexora.ps1
```

The script starts separate backend and frontend windows. Open the interface at
[http://127.0.0.1:5173](http://127.0.0.1:5173). The API docs are at
[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs), and the liveness check
is [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health). The API binds
to `127.0.0.1` by default. Stop the recorded server windows with:

```powershell
.\scripts\dev\stop-nexora.ps1
```

To run either service separately, use `scripts\dev\start-backend.ps1` or
`scripts\dev\start-frontend.ps1` in separate PowerShell windows. The API can
also be started from `backend\` with
`..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`.

### 4. Verify the setup

Run the offline regression suite from the repository root:

```powershell
.\scripts\quality\run-all-tests.ps1
```

Then check API health and provider configuration:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/health/ollama
```

The suite uses fixtures and mocks for regression coverage. It does not certify
live provider availability, current vacancies, source-site accuracy, or
production load/security. A real discovery run contacts external public search
and listing sites and may send extracted content to the configured LLM; inspect
the provider configuration and privacy implications before running one.

The frontend API URL defaults to `http://127.0.0.1:8000`. Set
`VITE_API_BASE_URL` in `frontend/.env.local` to change it. Never put a bearer
token in a `VITE_` variable: Vite embeds those values in browser assets. Enter
an optional `NEXORA_API_TOKEN` in the Settings page; the client keeps it in
memory for the current tab only.

## Configuration

Copy `backend/.env.example` to `backend/.env` and configure only the values you
need:

| Variable | Purpose |
| --- | --- |
| `OLLAMA_MODEL` | Local model name; defaults to `qwen2.5:3b`. |
| `OLLAMA_NUM_CTX` | Local context length; defaults to `2048`. |
| `OLLAMA_NUM_BATCH` | Local inference batch size; defaults to `128`. |
| `OLLAMA_MAX_CONCURRENCY` | Local model concurrency; defaults to `1`. |
| `OLLAMA_KEEP_ALIVE` | Model retention; defaults to `0` (unload after task). |
| `LLM_PRIMARY_PROVIDER` | Primary provider; new configurations default to Gemini. |
| `LLM_FALLBACK_PROVIDER` | Fallback provider; new configurations default to Ollama. |
| `GEMINI_API_KEY` | Gemini credential. Keep it out of source control. |
| `GEMINI_MODEL` | Gemini model name. |
| `NEXORA_API_TOKEN` | Optional bearer-token protection for API routes. Without it, API access is limited to loopback clients. |
| `NEXORA_CORS_ORIGINS` | Comma-separated allowed frontend origins; defaults to local Vite origins. |
| `NEXORA_DB_PATH` | Optional SQLite database path. Defaults to `backend/data/nexora.sqlite3`. |
| `NEXORA_APPLICATION_PORTAL_POLICIES` | JSON map of exact portal hosts, explicit `automation_permitted`, and allowed actions. Defaults to `{}` (all browser automation blocked). |

Portal-policy example (only after reviewing the portal's published terms):

```text
NEXORA_APPLICATION_PORTAL_POLICIES={"careers.example.org":{"automation_permitted":true,"allowed_actions":["inspect","fill","submit_browser"]}}
```

The host application must also register a browser or official API adapter for
that portal. The optional Playwright adapter uses an injected, user-managed
page; it does not launch a browser or save login sessions. Official API adapters
must source credentials from the host's secret manager and must not place them
in application records, URLs, error text, or logs.

`NEXORA_API_TOKEN` protects `/api/*` routes with a bearer token. Without it,
those routes are restricted to loopback clients. This is a local safeguard,
not a full production identity system. Never expose the API directly to the
public internet. A production deployment still needs TLS, managed identity
and authorization, secret management, rate limiting, database backups and
migrations, monitoring, and a supported process/container deployment. These
are not supplied by the current repository.

## API overview

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/health` | API health check. |
| `GET` | `/health/ollama` | Local model connection check. |
| `POST` | `/api/discovery/plan` | Produce a structured discovery plan. |
| `POST` | `/api/workflow/run` | Run bounded discovery through ranking and persistence. |
| `GET` | `/api/opportunities` | List persisted opportunities. |
| `GET` | `/api/opportunities/{id}` | Get an opportunity with source and evidence data. |
| `GET` | `/api/opportunities/{id}/application-checklist` | Return source-stated application details and user checks. |
| `GET` | `/api/applications` | List tracked applications. |
| `POST` | `/api/applications` | Start tracking an opportunity. |
| `PATCH` | `/api/applications/{id}` | Update an application status. |
| `GET` | `/api/candidate-facts` | List locally stored candidate facts and confirmation state. |
| `PUT` | `/api/candidate-facts` | Save candidate-supplied facts; only explicitly confirmed facts are used for preparation. |
| `POST` | `/api/applications/prepare` | Prepare reviewable application materials and form mappings. |
| `GET` | `/api/applications/{id}/preparation` | Preview preparation and submission attempts. |
| `POST` | `/api/applications/{id}/form-preview` | Inspect/map a form through a configured, policy-allowed browser adapter. |
| `POST` | `/api/applications/{id}/approve` | Approve an exact preparation revision and digest. |
| `POST` | `/api/applications/{id}/submit` | Execute a registered official API or permitted browser adapter after approval. |

See `/docs` for exact request and response schemas. Workflow runs are
synchronous and bounded to 1–10 requested results.

Application submissions are separately approval-gated and require a configured
adapter. The lifecycle distinguishes `prepared`, `awaiting_approval`,
`approved`, `submitted`, `submission_failed`, and `confirmation_unavailable`.
The general application status endpoint cannot mark an application submitted;
only the submission service can do that after recording a confirmation
reference or confirmation text. A timeout after attempting submission requires
checking the portal before retrying. A failed attempt may be retried only after
the user reviews and re-approves the same preparation. An uncertain attempt is
blocked pending manual portal verification.

## Tests and checks

Run the offline validation suite from the repository root:

```powershell
.\scripts\quality\run-all-tests.ps1
```

It checks model metadata, synthetic fixture consistency, focused backend
regressions, the frontend production build, and frontend unit tests. The
frontend production build is a build check; it does not mean a production
hosting configuration is included. The suite does not run live-source
accuracy, load, or full browser/API end-to-end tests.
Individual commands and their scope are documented in
[scripts/README.md](scripts/README.md).

The Phase 0 evaluation harness replays recorded predictions against
maintainer-labeled gold cases using `scripts/quality/run-eval.ps1`. The baseline
is not established until at least 60 human-labeled cases cover the required
source types; see [docs/eval-baseline.md](docs/eval-baseline.md). Synthetic
evidence fixtures are consistency checks, not accuracy labels.

## Data and Git hygiene

- Keep `.env`, API keys, bearer tokens, local databases, model weights, and
  generated discovery output out of Git.
- Small, reviewed regression inputs belong in `backend/tests/fixtures/`.
- Runtime discovery results are written under `data/discovery_runs/` and are
  ignored. They can contain large or changing source content.
- Do not store private candidate profiles or application information in test
  fixtures.

The repository has no verified license. Do not assume redistribution rights
until a license is added.

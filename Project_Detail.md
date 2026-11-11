# NEXORA Project Detail

This document explains NEXORA as it exists in this repository: what it is,
why it is built this way, and how its main parts work together. It is an
implementation guide, not a promise that every planned capability is complete.
When a behavior is limited or unverified, that is stated explicitly.

## 1. Project at a glance

### What

NEXORA is a local internship discovery and application research tool. It helps
a person find publicly advertised internships, inspect the source material,
understand stated requirements, compare opportunities against their profile,
and keep track of applications. The system can prepare reviewable application
materials using user-confirmed facts. Submitting an application is a distinct,
policy-controlled workflow and is disabled unless an adapter and portal policy
are configured.

### Why

Internship information is spread across search engines, job boards, universities,
government agencies, research institutes, and employer career sites. Listings
can be incomplete, stale, duplicated, or difficult to compare. NEXORA aims to
reduce the research and organization burden while keeping the original source
and uncertainty visible. It is designed to assist a user in making decisions,
not to silently decide that a listing is real, current, or suitable.

### How

The intended end-to-end path is:

```text
Describe search → Plan queries → Search sources → Resolve vacancy pages
→ Retrieve documents → Extract facts with evidence → Check evidence
→ Assess eligibility → Rank and corroborate → Persist → Review and track
```

The current implementation supports a bounded discovery workflow and local
application tracking. Results are persisted in SQLite. A React/TypeScript
frontend calls a Python FastAPI backend. LLM inference is routed through a
provider layer (Gemini for new configurations, with Ollama available for local
inference); deterministic parsing and policy logic remain in ordinary Python
services.

## 2. Product principles

### Evidence before inference

**What:** Each extracted vacancy fact should be traceable to source text.
Unknown or unsupported fields remain unknown or are flagged rather than being
filled by guesswork.

**Why:** Language models can produce plausible but unsupported details, and
vacancy pages often omit important information.

**How:** Extraction contracts include evidence quotations; validation compares
claims against retrieved content; deterministic metadata can be merged with
validated extraction. The opportunity detail view retains evidence and source
links for review. Evidence support does not establish that a statement is true
in the real world.

### Source provenance

**What:** NEXORA keeps URLs and discovery-source information associated with
opportunities.

**Why:** Users need to review the employer's original announcement, and duplicate
results can be found through multiple sources.

**How:** Source adapters identify candidate pages; URL resolution aims to get
from search results or listing pages to individual vacancy pages; within-run
deduplication retains additional source links. Coverage and cross-run identity
matching are not exhaustive.

### Verification is a signal, not a verdict

**What:** The system can show employer verification status and evidence-quoted
risk cues separately from extraction and eligibility.

**Why:** A domain or job-board presence alone cannot prove an employer or
vacancy is authentic. Conversely, a risk cue alone does not prove fraud.

**How:** Verification services inspect available source signals and report
review cues. Users should open the original announcement and independently
confirm current status before applying.

### User control and privacy

**What:** Application preparation uses candidate facts the user explicitly
confirmed. Submission requires a separate approval tied to an exact preparation
revision and content digest.

**Why:** Candidate details and external application actions have meaningful
privacy and real-world consequences.

**How:** Candidate facts are stored locally and selected for preparation only
when confirmed. The application workflow does not send candidate profile facts
to Gemini. Search-brief cloud processing is opt-in; public vacancy content may
be sent to Gemini for extraction. The app does not store portal passwords,
bypass sign-in or anti-bot mechanisms, solve CAPTCHAs, or automatically accept
legal declarations.

## 3. What the user can do

### Discover opportunities

**What:** Submit a natural-language search brief and, optionally, a candidate
profile and result limit. Discovery planning can also be previewed separately.

**Why:** A brief is easier to express than manually constructing many source
queries.

**How:** `POST /api/discovery/plan` produces a structured plan. The bounded
`POST /api/workflow/run` path plans queries, searches supported public sources,
resolves vacancy URLs, retrieves supported HTML or PDF content, processes
individual opportunities, and returns/persists results. Runs request between
one and ten results. Search only sees publicly accessible and indexed content;
site layout and availability change, so coverage is incomplete.

### Inspect and compare

**What:** Browse opportunities, source links, extracted fields, evidence,
eligibility, ranking explanations, and verification signals.

**Why:** Users need to judge whether the extracted information is useful and
whether it matches the original posting.

**How:** The API returns persisted opportunity records and detailed records;
the frontend presents them through dashboard, discovery, and opportunity pages.
Eligibility is conservative: missing facts can lead to unknown or needs-review
states rather than an assumed pass. Ranking is explainable and should be treated
as assistance, not an objective guarantee of fit.

### Track an application

**What:** Save an opportunity as an application and record status changes and
notes.

**Why:** Discovery is useful only if a person can organize follow-up work.

**How:** Application records and status history are stored in SQLite. Manual
status updates cannot set an application to submitted; that state is reserved
for the submission service after confirmation evidence has been recorded.

### Prepare and optionally submit

**What:** Prepare application materials and form mappings from confirmed facts,
preview them, approve a specific preparation, and optionally execute a
configured portal adapter.

**Why:** Preparation can reduce repetitive work while a review and approval
boundary keeps the user responsible for the exact content and action.

**How:** The separate application workflow prepares materials and can inspect
forms through registered adapters. Approval binds to one preparation revision
and digest. Submission checks approval, duplicate/recovery state, portal policy,
and adapter availability. A submission is recorded as submitted only when a
confirmation reference or text is persisted. If the attempt outcome is
uncertain, the state requires portal verification; users should not blindly
retry. Browser automation is opt-in per exact host and action, and uses an
injected user-managed page rather than launching or storing a logged-in browser.
Adapters are not enabled by default.

## 4. System architecture

```text
React + TypeScript frontend
        │ HTTP / JSON
        ▼
FastAPI API and workflow graph
        │
        ├── Discovery services ── public search and bounded retrieval
        ├── Agent and LLM runtime ── provider routing and prompts
        ├── Evidence, eligibility, ranking, verification services
        ├── Application preparation, approval, adapter submission
        └── LocalOpportunityStore ── SQLite
```

### Frontend

**What:** A browser client built with React, TypeScript, and Vite.

**Why:** It gives the user a coherent way to initiate discovery and inspect
results without coupling interface behavior to backend internals.

**How:** `frontend/src/lib/` handles API transport, `src/types.ts` contains
shared response types, `src/ui/components/` contains reusable UI, and
`src/ui/pages/` contains dashboard, discovery, opportunity, application,
preparation, and settings screens. The optional API token is kept in memory for
the active tab and must not be placed in a `VITE_` variable because Vite embeds
those values in browser assets.

### FastAPI backend

**What:** The local HTTP API and composition boundary for workflows.

**Why:** It keeps data access, policy enforcement, provider calls, and workflow
orchestration on the server side instead of trusting the browser for them.

**How:** `backend/app/main.py` constructs the API, middleware, route wiring, and
service dependencies. `/health` is a liveness check; `/health/ollama` checks the
configured local provider connection/model. API routes under `/api/` require a
configured bearer token when `NEXORA_API_TOKEN` is set; without it, requests
must come from loopback addresses. This is a local safeguard, not production
identity or authorization.

### Graphs and agents

**What:** Typed workflow states and named agent behavior for discovery and
application tasks.

**Why:** Explicit stages make data passed between steps easier to inspect and
maintain, while agents provide bounded LLM-assisted tasks such as planning and
extraction.

**How:** `backend/app/graph/` contains discovery and application workflow
orchestration and state; `backend/app/agents/` contains agent implementations
and their registry. The full discovery path is a bounded Python service
coordinated by a graph/facade rather than a fully autonomous multi-agent
system. Deterministic rules are used where suitable; LLMs are not given
unrestricted tools or authority to submit applications.

### Discovery service pipeline

**What:** Focused services divide search planning, source handling, document
processing, matching, and response construction.

**Why:** Keeping these responsibilities separate makes source and workflow
changes reviewable and preserves evidence/provenance across stages.

**How:** `workflow_planner.py` creates source-targeted plans; `search_service.py`
and `source_adapters.py` discover candidate pages; `workflow_source_resolver.py`
resolves candidates to original vacancy URLs; `workflow_document_processor.py`
coordinates bounded retrieval and extraction, validation, assessment, ranking,
and persistence of an opportunity; `workflow_matching.py` handles deterministic
matching and identity helpers; `workflow_result_builder.py` shapes results and
cross-result corroboration; `internship_workflow_service.py` provides the
stable facade used by API and graph callers.

### Model and prompt configuration

**What:** YAML registries, prompt files, generation defaults, and evaluation
fixtures describe model/provider capabilities and task routing.

**Why:** Provider names, prompts, and model identifiers should be reviewable and
configurable without scattering model assumptions through business logic.

**How:** `models/registry/` declares providers, models, and task routing;
`models/configs/` contains non-secret defaults; `models/prompts/` contains
role-specific instructions; `models/evaluations/` contains synthetic or
reviewed evaluation inputs. Actual provider calls live in
`backend/app/services/llm_service.py`. Credentials belong in backend
environment configuration, never in these registries or frontend settings.

### Persistence

**What:** Local SQLite persistence stores opportunities, their source/evidence
data, candidate facts, applications, preparation state, and history as defined
by the store/service schema.

**Why:** A local database supports repeatable review and tracking without
requiring a hosted account service.

**How:** `opportunity_store.py` is the local persistence boundary. The default
database is under `backend/data/`; `NEXORA_DB_PATH` can change it. Runtime
databases and discovery artifacts are local data and should not be committed.
Production migrations, managed backups, multi-user isolation, and recovery
operations are not supplied as a production system.

## 5. Important workflow details

### Discovery and extraction

1. The user brief is converted into a structured plan. Cloud planning is
   permitted only when the request opts in; otherwise provider routing uses the
   locally allowed path.
2. Source adapters issue bounded searches against supported public sources.
   Supported targets include public-sector, research, university, employer,
   and job-board sources; actual coverage depends on adapter behavior and public
   access.
3. Candidate links are normalized/resolved, including supported handling for
   some listing pages. This does not guarantee that every result resolves to an
   individual vacancy page.
4. Retrieval applies URL checks, redirect limits, and content/download bounds.
   It does not bypass access controls, sign-in, or anti-bot systems.
5. Parsers and an extraction agent produce structured fields with evidence.
   Evidence validation can remove or flag unsupported claims. A page fetch does
   not prove the listing is still open or authentic.
6. Eligibility and ranking compare vacancy facts to an optional candidate
   profile using local application logic. Candidate profile facts are not
   included in LLM prompts.
7. Results are deduplicated within the run where identity signals permit,
   corroboration and response data are assembled, and records are persisted.

### Eligibility and ranking

Eligibility checks source-stated requirements against supplied candidate
attributes. Missing source requirements or candidate facts remain uncertain;
the result can require review. Ranking combines explainable factors to help
sort results. It is not a hiring prediction, a promise of eligibility, or a
substitute for reading the posting.

### Application state and approval

The application lifecycle distinguishes preparation, approval, and execution.
Typical states include `prepared`, `awaiting_approval`, `approved`, `submitted`,
`submission_failed`, and `confirmation_unavailable`. Exact transitions are
enforced by application services. The user must review the exact generated
preparation before approving it. An approval does not silently carry forward
to changed material because the approval is tied to a revision and digest.

## 6. API surface

The API is documented interactively by FastAPI at `/docs` when the backend is
running. Main routes include:

| Route | Purpose |
| --- | --- |
| `GET /health` | Confirm the API process is responding. |
| `GET /health/ollama` | Check local Ollama connectivity and configured model availability. |
| `POST /api/discovery/plan` | Preview a structured discovery plan. |
| `POST /api/workflow/run` | Run bounded discovery, processing, ranking, and persistence. |
| `GET /api/opportunities` | List persisted opportunities with pagination. |
| `GET /api/opportunities/{id}` | Read an opportunity with source/evidence detail. |
| `GET /api/opportunities/{id}/application-checklist` | Show source-derived application information and manual checks. |
| `GET/POST /api/applications` | List or start tracking an application. |
| `PATCH /api/applications/{id}` | Update a permitted manual status and note. |
| `GET/PUT /api/candidate-facts` | Read or save locally held candidate facts and confirmation state. |
| `POST /api/applications/prepare` | Prepare reviewable application content. |
| `GET /api/applications/{id}/preparation` | Inspect preparation and submission-attempt state. |
| `POST /api/applications/{id}/form-preview` | Inspect/map a form through a configured, allowed adapter. |
| `POST /api/applications/{id}/approve` | Approve a preparation revision and digest. |
| `POST /api/applications/{id}/submit` | Execute an approved action through a registered adapter. |

The exact request/response schema in `backend/app/schemas/` and the running
`/docs` interface are authoritative if this overview and implementation differ.

## 7. Repository map

| Path | What it contains | Why it is separate / how it is used |
| --- | --- | --- |
| `backend/app/main.py` | FastAPI setup, middleware, routes | HTTP boundary and dependency wiring. |
| `backend/app/agents/` | Discovery, extraction, preparation, tracking agents | Bounded task behavior and agent registry. |
| `backend/app/graph/` | Typed discovery and application orchestration | Workflow state and stage coordination. |
| `backend/app/schemas/` | Pydantic contracts | Validates inputs and structures API/agent data. |
| `backend/app/services/` | Search, retrieval, LLM, evidence, ranking, persistence, application services | Domain logic and external integration boundaries. |
| `backend/tests/` | Automated backend regressions and fixtures | Protects known behavior with offline cases. |
| `backend/scripts/` | Backend diagnostics and legacy/development scripts | Focused investigation and backend-specific utilities. |
| `frontend/` | React/TypeScript UI and API client | User interaction and result review. |
| `models/` | Registries, prompts, configs, evaluation cases | Version-controlled model/task configuration and quality inputs. |
| `scripts/` | Setup, local startup, and quality commands | Repository-level repeatable developer workflows. |
| `docs/` | Architecture and implementation plans | Maintainer guidance and design history. |
| `data/` | Local runtime discovery outputs | Generated data kept separate from source code. |

## 8. Running locally

### What is required

Use Windows PowerShell, Python 3.11 or newer, Node.js 20 or newer, and npm.
Ollama is optional for local inference. Gemini requires a configured API key if
cloud inference is used.

### How to set up

From the repository root:

```powershell
.\scripts\setup\check-prerequisites.ps1
.\scripts\setup\setup-backend.ps1
.\scripts\setup\setup-frontend.ps1
Copy-Item backend\.env.example backend\.env
```

Configure only the provider values needed in `backend/.env`. For local Ollama,
start Ollama and pull the configured model. For Gemini, set `GEMINI_API_KEY`.
Do not commit `.env` files or put secrets in frontend variables.

Start both services with:

```powershell
.\scripts\dev\start-nexora.ps1
```

The interface defaults to `http://127.0.0.1:5173`; the API defaults to
`http://127.0.0.1:8000`. The API binds to loopback by default. Stop the
launcher-managed services with `scripts/dev/stop-nexora.ps1`.

### Why configuration matters

With cloud brief consent off, planning uses the local provider path. Public
vacancy page text may be sent to Gemini for extraction. Candidate profile data
is kept out of LLM prompts for eligibility/ranking and application preparation.
Users should understand these data paths and select providers accordingly.

## 9. Quality and evaluation

**What:** Automated tests and evaluation fixtures cover selected parsing,
workflow, privacy, routing, and application-policy behavior.

**Why:** Search and LLM systems can regress through ordinary code changes,
prompt changes, provider changes, and changes in external sites.

**How:** Backend regression tests, frontend unit tests, model-registry
validation, fixture checks, and frontend builds are available through
`scripts/quality/run-all-tests.ps1` and the focused scripts documented in
`scripts/README.md`. Fixture tests are offline and do not prove live source
coverage, current vacancy accuracy, provider availability, production security,
or load capacity. Phase 0 now includes a deterministic replay evaluator for
human-labeled cases and an explicit opt-in snapshot capture tool. The evaluation
baseline remains **unestablished** until the required 60-case stratified gold
set has been labeled by a human; synthetic fixture consistency is not an
accuracy measure. See `docs/eval-baseline.md`.

## 10. Security, privacy, and operating limits

- NEXORA is a local prototype. It does not include production hosting, TLS
  termination, managed identity, a managed database, monitoring, or a complete
  deployment/operations process.
- Keep the API bound to loopback unless a separately secured deployment is
  built. Optional bearer-token protection is not a complete identity system.
- Never commit API keys, bearer tokens, local databases, model weights, or
  private candidate/application data.
- Do not put secrets in Vite `VITE_` variables; browser bundles expose them.
- Public search/retrieval respects access boundaries and is bounded. It does
  not log in, circumvent access controls, or defeat anti-bot measures.
- Public content sent to an LLM depends on provider configuration and user
  consent behavior. Review the configured provider before live discovery.
- Platform pages and vacancy content change. Retrieval success is not proof of
  freshness, authenticity, eligibility, or application success.
- Automated portal actions are disabled by default. Enabling any action
  requires an exact-host policy and a registered adapter. Portal terms and
  permitted actions must be reviewed by the operator.
- A timeout during a submission attempt can leave the external result
  uncertain. Check the portal before another attempt.
- The repository has no verified license; do not assume redistribution rights.

## 11. Current status and next maturity gaps

NEXORA is a local MVP/prototype. Implemented pieces include bounded discovery,
source/evidence records, conservative eligibility and explainable ranking,
initial verification cues, SQLite persistence, a React interface, and gated
application preparation/submission interfaces. The system's practical search
coverage and factual accuracy are not established across representative
vacancies or candidate profiles.

Moving toward production would require, at minimum, measured live-source and
eligibility accuracy, broader regression/evaluation coverage, a supported
deployment model, managed identity and authorization, TLS, database migration
and backup strategy, secret management, operational monitoring, and security
review. These are future engineering requirements, not features supplied by
this repository today.

## 12. How to read the other project documents

- `README.md` is the concise setup and operator guide.
- `docs/modular-architecture.md` defines current module boundaries and change
  rules.
- `NEXORA_AGENTIC_AI_ARCHITECTURE.md` and the agentic implementation plan
  describe architecture goals and design history; treat implementation code as
  authoritative where plans are aspirational.
- `NEXORA_README_MultiSource.md` records the multi-source discovery direction
  and implementation history.
- `NEXORA_ROOT_FOLDERS_STRUCTURE.md` describes repository organization goals.
- `docs/implementation-roadmap.md` and
  `docs/root-folders-implementation-plan.md` record phased work and acceptance
  ideas; checked/unchecked items may lag actual code.

When documentation conflicts, prefer the current route schemas, service code,
configuration examples, and regression tests, then update the documentation to
match verified behavior.

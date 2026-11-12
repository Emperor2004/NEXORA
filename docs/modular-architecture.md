# Modular architecture

This document describes the current module boundaries and the direction for
future changes. Keep orchestration at the edges and business logic in focused
modules with explicit inputs and outputs.

## Backend

- `app/main.py` owns FastAPI construction, middleware, and route wiring.
- `app/agents/` contains agent behavior and the registered agent catalog.
- `app/graph/` owns typed workflow state and graph orchestration.
- `app/schemas/` owns request, response, and agent contracts.
- `app/services/` contains single-purpose domain and integration services.
- `workflow_planner.py` builds the discovery plan and source-targeted queries.
- `workflow_source_resolver.py` resolves search results and LinkedIn listing
  pages to original vacancy URLs.
- `workflow_document_processor.py` retrieves, extracts, verifies, assesses,
  ranks, deduplicates, and persists one vacancy record per call.
- `workflow_matching.py` contains deterministic identity and listing-match
  helpers.
- `workflow_result_builder.py` performs cross-result corroboration and shapes
  the workflow response.
- `internship_workflow_service.py` remains the stable workflow facade used by
  API and graph callers; it coordinates those modules.
- `application_workflow_service.py` coordinates candidate facts, application
  preparation, and form mapping independently of vacancy discovery.
- `application_approval_service.py` binds user approval to one preparation
  revision and content digest.
- `application_submission_service.py` enforces approval, duplicate checks,
  portal policy, controlled recovery, and confirmation evidence before setting the
  submitted state.
- `evaluation_metrics.py` computes deterministic field, evidence, resolution,
  deduplication, eligibility, and risk metrics from human-labeled replay cases.
  The standalone runner lives in `backend/scripts/run_eval.py`; it consumes
  recorded predictions and makes no LLM calls.
- Evaluation runs are stored by an additive version 3 SQLite migration in
  `eval_runs`. This table stores report/configuration JSON and does not rewrite
  existing opportunity or application records.
- `ats/` provides typed scrapers/adapters for Ashby, Greenhouse, Lever, and Workable
  with polite rate limiting, robot-exclusion checks, and cached HTTP fetching.
- `employer_registry.py` & `identity_resolver.py` resolve employer identity and canonical
  career domains from seeds and ATS listings.
- `extraction_cascade.py` & `heuristic_extractor.py` implement tiered extraction (JSON-LD
  → deterministic regex → local LLM → cloud LLM fallback) with cross-tier contradiction detection.
- `quota_governor.py` & `llm_router.py` enforce RPM/TPM/RPD token buckets, circuit breaking,
  usage audit ledgers, and a strict privacy boundary: `CANDIDATE_PROFILE` data can never reach cloud LLMs.
- `source_bandit.py`, `query_reformulator.py`, and `search_loop_controller.py` implement
  a Thompson-sampling multi-armed bandit to allocate search budgets dynamically across sources.
- `verification_signals.py` & `verification_aggregator.py` compute pure signals and composite
  explainable review levels (`low`, `medium`, `high`) without emitting false authenticity verdicts.
- `eligibility_service.py` & `ranking_service.py` provide evidence-cited structured requirement
  parsing (tri-state `met`, `not_met`, `unknown`) and multi-factor ranking with configurable weights.
- `run_report_service.py` aggregates run reports (`GET /api/runs/{id}`) and structured log
  sanitization (redacting PII and API keys).
- `portal_adapter_registry.py` defines provider-independent official API and
  browser adapter boundaries. Browser-specific code stays in
  `services/browser_adapters/`; adapters are not enabled by default.
- `application_preparation_agent.py` and `application_tracking_agent.py` use
  confirmed facts and persisted evidence; neither can bypass submission policy.
- `graph/application_workflow.py` prepares applications in a separate graph.
  Approval and final submission stay at explicit API edges.

## Frontend

- `src/lib/` contains API transport and shared request logic.
- `src/ui/components/` contains reusable domain components and query hooks.
- `src/ui/pages/` contains one page module per user-facing workflow area.
- `src/ui/App.tsx` owns route composition, the shared shell, and top-level
  query/mutation wiring.
- `src/types.ts` defines shared API response types.

## Change rules

1. Keep external API routes and request/response shapes stable unless a
   deliberate API change is part of the task.
2. Put deterministic transformations in pure helpers where practical.
3. Keep I/O behind existing service interfaces; do not mix UI rendering,
   network access, database writes, and workflow policy in one module.
4. Preserve source provenance and field evidence through every module boundary.
5. Add focused regression coverage when a module contract or workflow behavior
   changes.
6. A `submitted` status requires persisted confirmation evidence; general status
   edits cannot set it.
7. Never persist portal passwords in application records or log form contents.

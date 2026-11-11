# NEXORA — Autonomous Multi-Agent Internship Platform
## Master Architecture, Implementation Phases and Engineering Requirements

**Purpose:** This document is the implementation specification for evolving the existing NEXORA repository into a persistent, hybrid, autonomous internship discovery and application platform.

**Important:** This is the target architecture, not proof that any feature is already implemented. Audit the repository and verify every capability before changing code.

---

## 1. Product objective

NEXORA should independently pursue user-defined internship objectives by discovering opportunities, retrieving and extracting vacancy information, verifying employers and postings, evaluating eligibility, ranking opportunities, preparing applications, filling supported forms, and tracking outcomes.

It should operate as a persistent agentic system rather than a chatbot that waits for each instruction. It should plan tasks, execute them, evaluate results, recover from failures, and resume unfinished work.

Consequential external actions—especially final application submission, legal declarations, payments, and external communications—must require explicit user authorization.

## 2. Environment and constraints

Use these as the known development constraints; verify the current repository and runtime before implementation.

| Area | Target / constraint |
|---|---|
| OS | Windows 11 |
| CPU memory | 16 GB RAM |
| GPU | NVIDIA RTX 3050 Ti, 4 GB VRAM |
| Backend | Existing Python / FastAPI project |
| Frontend | Existing React + TypeScript project |
| Orchestration | Existing LangGraph integration |
| Local inference | Ollama |
| Persistence | Existing SQLite implementation initially |
| Deployment | Hybrid, local-first |
| Cost | Prefer free and open-source technologies; no mandatory paid API or cloud service |

### Resource and model policy

- Use open-weight models with clearly documented licenses; verify the exact checkpoint license.
- Prefer small quantized models suitable for the available hardware.
- Use one shared inference service, not a separate model instance for every agent.
- Start with serialized local inference and configurable concurrency.
- Support on-demand model loading/unloading, bounded context length, timeouts and graceful failure.
- Route tasks by complexity and use deterministic Python services whenever possible.
- Do not make Gemini or any paid API mandatory.
- Measure real RAM, VRAM, latency and task quality; do not infer runtime fit from model download size.

## 3. Target architecture

### 3.1 Autonomous control plane

A persistent control plane should coordinate:
- User objectives and candidate profile.
- Durable task queue and scheduler.
- LangGraph workflows and checkpoints.
- Agent registry, permissions and execution traces.
- Shared LLM/model service.
- Source adapters and retrieval services.
- Database and audit history.
- Approval queue for consequential actions.
- Frontend control dashboard.

### 3.2 Specialist agents

Use a Supervisor/Orchestrator with specialist agents. Agents share canonical workflow state and a common model service; they must not each load their own model.

| Agent | Primary responsibility |
|---|---|
| Supervisor / Orchestrator | Plan, delegate, evaluate results, route work, recover and escalate |
| Candidate Profile | Maintain verified candidate facts, preferences and approved documents |
| Discovery Planning | Convert objectives into structured search plans and queries |
| Multi-Source Discovery | Search permitted government, academic, research, employer and job-board sources |
| Source Resolution & Deduplication | Resolve canonical URLs, merge duplicates and preserve provenance |
| Document Retrieval | Safely retrieve public HTML/PDF content |
| Opportunity Extraction | Extract structured vacancy fields with field-level evidence |
| Employer & Vacancy Verification | Assess employer identity, posting authenticity and evidence-backed risk indicators |
| Eligibility Assessment | Apply hard requirements and distinguish eligible, ineligible and unknown |
| Ranking & Recommendation | Produce configurable, explainable opportunity rankings |
| Application Preparation | Prepare truthful, tailored resumes, cover letters and form answers |
| Application Execution | Fill supported forms and execute authorized workflows where permitted |
| Application Tracking | Record submissions, confirmation evidence, deadlines and status changes |

Agents must have typed input/output contracts, defined tool permissions, bounded retries and inspectable execution traces. Keep deterministic business logic outside LLM prompts wherever practical.

## 4. Implementation phases

Implement phases incrementally. Respect dependencies and do not claim completion until tests and evidence support it.

### Phase 0 — Repository audit and architecture validation
- Inspect the full repository, documentation, environment configuration, database, APIs, agents, frontend and tests.
- Identify implemented, partial, missing, duplicated and untested features.
- Verify current runtime behaviour rather than trusting README claims.
- Produce current-state architecture, target architecture, gap analysis, agent/tool permission matrix, database plan, resource strategy, phase dependencies and file-by-file roadmap.
- Do not make source changes during the initial audit.

**Deliverable:** Audited architecture and approved implementation plan.

### Phase 1 — Persistent autonomous runtime
- Implement durable task and workflow records, task queue, priorities, dependencies, idempotency and task leases/locking.
- Add scheduler integration (e.g. APScheduler) while keeping durable task state in the database.
- Support pending, running, paused, waiting-for-approval, completed, failed and cancelled states.
- Add checkpoints, graceful shutdown, startup recovery, interrupted-task recovery, retries, timeouts and cancellation.
- Prevent duplicate scheduled executions and concurrent execution of the same task.
- Provide structured logs and execution history.

**Deliverable:** Runtime that safely resumes unfinished work after a Windows restart.

### Phase 2 — Resource-aware LLM infrastructure
- Build a shared provider-independent inference interface and model registry.
- Integrate Ollama, model routing, prompt registry, structured-output validation and health checks.
- Add on-demand loading/unloading, serialized local inference initially, configurable context and concurrency limits.
- Handle unavailable models, timeouts, malformed outputs and memory pressure gracefully.
- Measure RAM, VRAM, latency, output validity and task quality.
- Keep paid providers optional.

**Deliverable:** A model service that does not make the entire application dependent on Ollama being available.

### Phase 3 — Supervisor and multi-agent orchestration
- Implement Supervisor and specialist agent registry.
- Use LangGraph for typed task/result envelopes, shared state, conditional routing, dependency management and checkpoints.
- Add agent permissions, retries, human-review interrupts and execution traces.
- Parallelize only independent tasks and respect local inference limits.
- Keep business rules and calculations deterministic.

**Deliverable:** Recoverable, observable multi-agent workflows.

### Phase 4 — Candidate profile and objective management
- Store candidate education, skills, projects, experience, interests, documents and preferences.
- Support configurable hard constraints and soft preferences: location, duration, stipend, research area, availability and dates.
- Validate profile completeness and request missing facts rather than inventing them.
- Add profile/document versioning and consent controls for external processing.

**Deliverable:** Versioned candidate profile and reusable search objectives.

### Phase 5 — Multi-source internship discovery
- Build modular source adapters for official government portals, ministries, ISRO, DRDO, CSIR, IITs, IISc, NITs, IISERs, university labs, research organizations, employer career pages and relevant job boards.
- Candidate job-board targets may include Internshala, Indeed, Naukri, Foundit, Wellfound and LinkedIn.
- Use supported public access methods, official APIs/feeds where available, and source-specific adapters.
- Add query generation, pagination where permitted, rate limiting, retries, source health, incremental discovery, provenance and cross-source deduplication.
- Preserve original vacancy and application URLs.
- Respect terms, robots policies, access restrictions and anti-bot controls. Do not assume every source permits automation or exposes an API.

**Deliverable:** Multi-source discovery with honest coverage and source-health reporting.

### Phase 6 — Retrieval, extraction and evidence validation
- Safely retrieve permitted HTML and PDF documents with bounded size, redirects and SSRF protections.
- Use deterministic parsers before LLM extraction where suitable.
- Extract title, employer, location, work mode, duration, stipend, eligibility, deadline and application instructions.
- Validate schemas and attach field-level evidence, source URL and retrieval timestamp.
- Preserve unknown values, conflicts and provenance.
- Evaluate extraction accuracy; exception-free execution is not proof of correctness.

**Deliverable:** Evidence-backed structured vacancy records.

### Phase 7 — Employer and vacancy verification
- Verify employer identity separately from the credibility of the discovery platform.
- Check official domains, contact consistency, original announcements, application URLs and suspicious redirects.
- Detect evidence-backed indicators such as application fees, impersonation, unsupported compensation claims and copied listings.
- Maintain separate employer and vacancy verification statuses.
- Support verified, partially verified, unverified, conflicting evidence and high-risk-indicator states.
- Route ambiguous cases to human review; never present an indicator as proven fraud without evidence.

**Deliverable:** Explainable verification results and review queue.

### Phase 8 — Eligibility and explainable ranking
- Evaluate hard requirements independently from soft preferences.
- Distinguish eligible, ineligible and unknown.
- Explain every decision and identify missing evidence.
- Rank using configurable weights for relevance, stipend, duration, location, research fit, deadline and credibility.
- Never allow a high ranking score to override a failed mandatory requirement.

**Deliverable:** Auditable eligibility decisions and configurable recommendations.

### Phase 9 — Application preparation
- Select approved resume versions and generate tailored drafts, cover letters and application answers.
- Ground all claims in verified candidate-profile facts.
- Map candidate facts to application fields and identify missing required information.
- Validate generated content, version documents and provide previews.
- Do not fabricate skills, experience, grades, projects or achievements.

**Deliverable:** Reviewable, truthful application packages.

### Phase 10 — Browser automation and application execution
- Prefer official application APIs where available.
- Provide modular adapters for supported portals; use browser automation (e.g. Playwright) only where permitted.
- Inspect forms, map fields, fill approved data, upload approved documents and save drafts where supported.
- Handle session expiry, recoverable errors and confirmation detection.
- Prevent duplicate applications.
- Require application-specific explicit approval before final submission.
- Never bypass CAPTCHA, authentication, access controls or anti-bot protections.
- Never make payments, invent mandatory answers or automatically accept legal declarations.
- Never mark submitted without reliable submission evidence.

**Deliverable:** Policy-compliant form preparation and authorized submission workflows.

### Phase 11 — Autonomous monitoring and follow-up
- Schedule rediscovery and detect newly published or changed vacancies.
- Monitor deadlines and application status where permitted.
- Track follow-up dates and reminders.
- Retry recoverable failures and preserve a complete application history.
- Provide user-configurable monitoring intervals and notifications.
- Require approval before sending external follow-up messages.

**Deliverable:** Persistent opportunity and application monitoring.

### Phase 12 — Frontend autonomous control dashboard
Provide real, backend-connected views for:
- Overview and system health.
- Autonomous control (start, pause, resume, stop).
- Candidate profile and search objectives.
- Agent activity and execution traces.
- Discovery results and opportunity details.
- Verification evidence and risk indicators.
- Eligibility and ranking explanations.
- Application preparation and document previews.
- Approval queue and application tracker.
- Execution history, errors and notifications.
- Model, RAM and VRAM usage.
- Schedules and settings.

Do not display fabricated metrics, placeholder agent activity or simulated success as real system state.

**Deliverable:** Operational dashboard reflecting actual backend state.

### Phase 13 — Hybrid Windows deployment and recovery
- Run core services locally when the PC is available.
- Integrate Windows Task Scheduler or a suitable supervisor for startup.
- Start backend/runtime automatically; frontend startup should be configurable.
- Preserve state locally and recover after restarts.
- Handle shutdown, connectivity loss, reconnection and Ollama unavailability.
- Add local database backup, log rotation and configuration validation.
- Keep cloud coordination optional and modular.
- Document that a powered-off PC cannot execute local work and free cloud hosting may sleep or impose quotas.

**Deliverable:** Reliable local-first hybrid operation.

### Phase 14 — Security, testing and hardening
- Enforce input validation, SSRF protection, safe file handling, secret isolation, API authentication, CORS restrictions and rate limits.
- Protect credentials and personal data.
- Treat retrieved web content as untrusted data, not instructions; defend against prompt injection.
- Add database migrations, backups, audit logs, permission enforcement and resource limits.
- Test units, integrations, recovery, routing, extraction accuracy, deduplication, verification, browser adapters, frontend and end-to-end workflows.
- Use synthetic regression fixtures without claiming they prove live-source accuracy.

**Deliverable:** Tested security and reliability baseline with documented limitations.

### Phase 15 — Evaluation and continuous improvement
Track measurable indicators:
- Discovery coverage and source availability.
- Duplicate rate.
- Extraction accuracy and evidence validity.
- Verification quality.
- Eligibility accuracy and ranking usefulness.
- Application preparation quality.
- Submission confirmation rate.
- Workflow recovery and agent failure rates.
- RAM/VRAM consumption and inference latency.

Maintain evaluation datasets and regression tests. Use observed failures to improve adapters, prompts and routing. Do not allow autonomous modification of production code; code changes require developer review and tests.

**Deliverable:** Repeatable evaluation and controlled improvement process.

## 5. Cross-phase engineering rules

1. Audit before editing; reuse verified working components.
2. Implement one coherent phase at a time; do not attempt a massive rewrite.
3. Separate scheduling, durable state, orchestration, agent logic and business services.
4. Use typed contracts, validated schemas and explicit agent permissions.
5. Preserve source provenance and evidence for important decisions.
6. Keep LLM calls out of deterministic operations.
7. Never invent candidate facts, vacancy facts, source coverage or test results.
8. Keep credentials, tokens, databases, personal data and model artifacts out of Git.
9. Respect source terms, robots policies, rate limits and access controls.
10. Require explicit approval for consequential external actions.
11. Maintain backward compatibility where practical.
12. Update documentation to reflect only verified implementation status.
13. Add regression tests for existing behaviour before changing fragile modules.
14. Keep local resource usage configurable and observable.
15. Avoid unnecessary dependencies and mandatory paid services.

## 6. Phase completion protocol

For every phase, report:
- Scope completed and scope deferred.
- Files created, modified and removed.
- Database/schema changes.
- Tests executed and exact results.
- Resource measurements where relevant.
- Known limitations and security considerations.
- Documentation updated.
- Recommended next phase and dependencies.

Do not mark a phase complete if its acceptance tests fail or its key behaviour has not been verified. Do not silently proceed through major phases without presenting the phase report.

## 7. Overall acceptance criteria

NEXORA is functionally complete when it can:
1. Start its local runtime automatically after Windows startup.
2. Recover unfinished tasks without duplicate execution.
3. Run persistent, observable multi-agent workflows.
4. Discover internships across multiple permitted sources.
5. Preserve original links, provenance and evidence.
6. Verify employers and specific vacancies independently.
7. Assess eligibility and rank opportunities transparently.
8. Prepare truthful application documents and form answers.
9. Fill supported application forms within site policies.
10. Require application-specific approval before submission.
11. Verify and track submission outcomes.
12. Continue monitoring vacancies and applications.
13. Operate within configured RAM and VRAM limits.
14. Recover from network, model, agent and process failures.
15. Present accurate system state in the dashboard.

The objective is a maintainable, persistent autonomous system—not a collection of disconnected scripts or a chatbot with multiple agent labels.

---

## 8. How to use this specification with Codex

### Initial instruction
Start with Phase 0 only. Inspect the actual repository and produce the audit, gap analysis, target architecture, phase dependency map and file-by-file implementation roadmap. Do not modify source files during this audit.

### Implementation instruction
After reviewing and approving the roadmap, implement only the next approved phase. Run relevant regression tests, report exact results, update documentation and wait for review before proceeding to the next phase.

### Change-control instruction
If repository evidence conflicts with this specification, explain the conflict and recommend a correction before making a broad architectural change. Do not assume planned features are already implemented.

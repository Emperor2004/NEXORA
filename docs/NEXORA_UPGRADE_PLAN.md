# NEXORA Upgrade Plan: Deterministic-First, Zero-Cost, Evidence-Gated

**Status:** proposal. **Audience:** the maintainer and coding agents (Codex).
**Source of truth for current behavior:** repository code and tests, then `Project_Detail.md`. Where this plan and the code disagree about what exists today, the code wins. Where they disagree about what should exist, this plan wins.

---

## 0. Rules of engagement for coding agents

1. **Read first:** `Project_Detail.md`, `README.md`, `docs/modular-architecture.md`, `scripts/README.md`, `backend/app/schemas/`, `backend/tests/`.
2. **One phase at a time, in order.** Do not start Phase N+1 until Phase N's acceptance criteria pass.
3. **Phase 0 (eval harness) gates everything else.** No change to extraction, ranking, verification, or search logic may merge before a baseline exists in `docs/eval-baseline.md`. Without a baseline, improvement is unmeasurable.
4. **Additive changes only** to API routes, response schemas, and SQLite tables unless a phase says otherwise. Existing tests must keep passing.
5. **Tests are offline.** The default test run makes no live network calls and no real LLM calls. Use recorded fixtures and fakes. Live checks sit behind an explicit opt-in script or marker.
6. **No secrets** in code, fixtures, logs, or frontend variables.
7. **Never implement:** CAPTCHA solving, sign-in or access-control bypass, anti-bot evasion, circumventing `robots.txt` or site terms, rotating API keys or projects to evade quotas, expanded auto-submission, or sending candidate profile data to a cloud LLM.
8. **Every phase ends with:** passing tests (`scripts/quality/run-all-tests.ps1`; if PowerShell is unavailable, run the equivalent `pytest` / `npm` commands from `scripts/README.md` and say which), updated docs, and an entry in `docs/upgrade-log.md` stating what changed, what was verified, and what was **not** verified.
9. **Unverifiable externals:** if behavior depends on a live external service (an ATS endpoint, RDAP, a search backend), implement it behind an interface with fixtures, mark it `UNVERIFIED` in a code comment and in docs, and list it in the phase report. Never claim it works.
10. **Stop and report, do not guess,** if: acceptance criteria are ambiguous; a change breaks an existing test for non-obvious reasons; or a requirement conflicts with rule 7.

---

## 1. Goals and non-goals

### Goals

| ID | Goal | How it is measured |
| --- | --- | --- |
| G1 | Higher factual reliability of extracted vacancies | Field-level precision/recall on the gold set |
| G2 | Less LLM dependence | LLM calls per vacancy, before vs. after |
| G3 | Zero recurring cost | System completes a run using only free Gemini quota and local Ollama; degrades gracefully when quota is exhausted |
| G4 | Freshness and cross-run identity | Dedup precision/recall; stale-listing detection rate |
| G5 | Bounded agentic search | Search loop adapts to measured yield and stops by explicit criteria |
| G6 | Preserve privacy boundaries | Tests proving candidate data never reaches a cloud provider |

### Non-goals

Production hosting, multi-user auth, guaranteed coverage, expanding automated submission, bypassing any access control, replacing the user's judgment on whether a listing is real or suitable.

---

## 2. Constraints and facts the design depends on

| Constraint | Implication | Status |
| --- | --- | --- |
| Zero recurring cost | Cloud LLM use must be budgeted; local Ollama is the fallback | Required |
| Gemini free-tier per-model limits are shown in the AI Studio console, not on the public docs page | **Never hard-code limits.** Governor reads limits from config; maintainer copies current values from AI Studio | Maintainer must fill in |
| Gemini limits apply per project, not per key | Extra keys in one project add nothing; do not create projects to evade limits | Verify in AI Studio |
| Free-tier prompts may be used by Google to improve its products | Only `PUBLIC_VACANCY` text goes to Gemini by default | Verify against current Google terms before relying |
| Ollama hardware is unknown | Local model is configurable; the Ollama tier is optional and the system must work with it disabled | Maintainer to specify |
| External sites change layout and availability | Adapters are isolated and fixture-tested; failures degrade to `needs_review` | Ongoing |
| Repository license is unverified | Do not copy third-party code verbatim; prefer small, permissively licensed dependencies | Ongoing |

---

## 3. Design principles

- **P1. Deterministic first, LLM last.** Prefer structured data (ATS JSON, JSON-LD) over heuristics over local LLM over cloud LLM.
- **P2. Evidence gate.** Every extracted field carries a source quote that exists in the retrieved text. Unsupported fields are dropped or flagged.
- **P3. Unknown beats guess.** Missing or conflicting data yields `unknown`, `conflict`, or `needs_review`. Never fill gaps.
- **P4. Budget-aware.** Every LLM call, fetch, and query passes through a budget. Exhaustion degrades behavior; it never crashes a run.
- **P5. Measure before and after.** No behavior change without an eval delta in the phase report.
- **P6. Signals, not verdicts.** Verification and ranking explain themselves; they do not declare a listing real or a candidate suitable.
- **P7. Data classification governs routing.** What data a call carries decides which provider may receive it.

---

## 4. Target architecture

```text
Search brief ──► Planner ──► Yield-driven search loop (bounded, budgeted)
                                 │
          ┌──────────────────────┼───────────────────────┐
          ▼                      ▼                       ▼
   Employer registry     Source adapters          Sitemap / RSS /
   (ATS feeds, polled)   (public pages)           seed lists
          └──────────────┬───────┴───────────────────────┘
                         ▼
              Resolve + fetch (bounded, polite, cached)
                         ▼
              Extraction cascade (field-level merge)
              T1 ATS JSON / JSON-LD     (free, deterministic)
              T2 cleaned text + heuristics (free)
              T3 Ollama, schema-constrained (free, local)
              T4 Gemini Flash-class     (quota, escalation only)
                         ▼
              Evidence validation + conflict detection
                         ▼
        Verification signals │ Eligibility (tri-state) │ Ranking (explainable)
                         ▼
              Identity resolution + persistence (SQLite)
                         ▼
              Run report (calls, tokens, fallbacks, yield, reasons)
```

### Data classes and provider policy

| Data class | Ollama (local) | Gemini (free tier) |
| --- | --- | --- |
| `PUBLIC_VACANCY` (public posting text) | Allowed | Allowed (default) |
| `USER_BRIEF` (search brief text) | Allowed | Only with the existing explicit opt-in |
| `CANDIDATE_PROFILE` (confirmed candidate facts) | Only if `NEXORA_LOCAL_PROFILE_LLM=true` (default `false`) | **Never**, enforced in code and covered by a test that fails if misconfiguration could route it |

---

## 5. Data model additions (SQLite)

Introduce **versioned migrations** first (a `schema_migrations` table plus numbered migration files next to `opportunity_store.py`). All changes are additive.

| Table / change | Key columns | Purpose |
| --- | --- | --- |
| `employers` | `id`, `name`, `canonical_domain`, `ats_type`, `ats_token`, `first_seen`, `last_polled`, `poll_status` | Company registry for feed polling |
| `posting_snapshots` | `id`, `identity_key`, `source_type`, `url`, `content_hash`, `fetched_at`, `http_status`, `raw_ref` | Change detection, freshness, closed-listing detection |
| `extraction_cache` | `content_hash`, `schema_version`, `prompt_version`, `model_id`, `tier`, `output_json`, `evidence_ok`, `created_at` | Never extract the same content twice |
| `llm_usage_ledger` | `id`, `ts`, `provider`, `model`, `task`, `data_class`, `input_tokens`, `output_tokens`, `status`, `latency_ms` | Budget enforcement and run reports |
| `deferred_tasks` | `id`, `task_type`, `payload_ref`, `reason`, `not_before`, `status` | Work postponed when quota is exhausted |
| `source_stats` | `source_id`, `queries`, `resolved`, `valid_vacancies`, `failures`, `updated_at` | Bandit-based source allocation |
| `eval_runs` | `id`, `ts`, `git_sha`, `config_json`, `metrics_json` | Track metric history |
| `opportunities.identity_key` (new column) | normalized employer + title + location + canonical apply URL | Cross-run dedup |
| Field provenance (new column or table) | field, value, tier, evidence quote, confidence | Show which tier produced each field |

---

## 6. Phases

Each phase lists tasks, then **acceptance criteria**. A phase is done only when every criterion passes.

### Phase 0: Baseline and evaluation harness (blocks all other phases)

**Why:** every later claim of improvement depends on this.

**Tasks**
- 0.1 **Gold set format** under `models/evaluations/gold/`. One JSON per case: `case_id`, `source_url`, `snapshot_path` (saved HTML/PDF), `expected` (title, employer, location, remote_policy, stipend, duration, deadline, requirements[], apply_url; explicit `null` where the posting does not state it), `is_open_label`, `risk_label` (`legit` | `suspicious` | `scam` | `unknown`), `source_type`, `notes`.
- 0.2 **Snapshot tool** (manual, opt-in network): saves a page to `snapshot_path` with a hash and fetch date. Strips tracking identifiers.
- 0.3 **Metrics module**: per-field precision/recall/F1 with documented normalization (dates, currency, whitespace, unicode); evidence-support rate; unsupported-claim rate; resolve-to-vacancy rate; dedup precision/recall; eligibility accuracy on synthetic profiles; risk-signal precision/recall.
- 0.4 **Runner**: `backend/scripts/run_eval.py` plus `scripts/quality/run-eval.ps1`. Two modes: `replay` (uses recorded LLM outputs, deterministic, default in CI) and `live` (manual, opt-in). Writes an `eval_runs` row, `data/eval/<timestamp>.json`, and a Markdown summary.
- 0.5 **Baseline report**: run against current code, commit `docs/eval-baseline.md`.

**Acceptance**
- At least 60 labeled cases, stratified across ATS-hosted, university, government, employer-site, and job-board/PDF sources. Target 150 over time.
- Replay mode is deterministic: identical input produces identical metrics.
- Baseline report committed and lists the metric definitions.
- **Maintainer-supplied:** ground-truth labels are written by a human. An agent must not invent labels; it may only build the tooling and pre-fill candidates for human review.

---

### Phase 1: Structured-source tier

**Why:** structured data is free, deterministic, and avoids the quota entirely.

**Tasks**
- 1.1 **JSON-LD extractor** (`services/structured_extractors/jsonld.py`): parse `application/ld+json`, handle `@graph` and arrays, tolerate malformed JSON. Map `JobPosting` fields (title, hiringOrganization, jobLocation, employmentType, datePosted, validThrough, baseSalary, identifier). Store the raw JSON-LD snippet as the evidence.
- 1.2 **ATS adapter interface** (`services/ats/base.py`): `detect(url) -> AtsRef | None`, `list_postings(ref)`, `get_posting(ref, posting_id)`. Implement Greenhouse, Lever, Ashby, Workable adapters **against fixtures built from each vendor's official documentation**. Mark each `UNVERIFIED` against live endpoints. Enable via `NEXORA_ATS_ADAPTERS=greenhouse,lever`.
- 1.3 **Polite fetching**: identifying User-Agent, per-host rate limit, conditional requests (ETag / If-Modified-Since), `robots.txt` respected, redirect and size bounds (reuse existing retrieval bounds).
- 1.4 **Employer registry** populated by (a) a manual seed file `data/seeds/employers.yaml`, (b) detection from already-resolved vacancy URLs and embedded ATS links. **Never brute-force or guess ATS tokens.**
- 1.5 **Incremental polling and diff**: new / changed / removed postings via `content_hash`; mark `closed` after a configurable grace period; persist snapshots.
- 1.6 **Cross-run identity**: compute `identity_key`; merge duplicates while retaining all source URLs.

**Acceptance**
- Fixture tests for each adapter and for JSON-LD edge cases (missing fields, multiple postings, malformed JSON).
- Polling is idempotent: two consecutive runs on unchanged data add zero rows.
- Removal and reopen detection tested with a fake clock.
- Near-duplicate identity tests (same role posted on two boards, minor title variations).
- The Phase 1 path makes **zero** LLM calls (test with a provider fake that raises on use).
- Eval delta reported against the Phase 0 baseline.

---

### Phase 2: Extraction cascade and cache

**Tasks**
- 2.1 **Text cleaning** (`services/text_cleaning.py`): main-content extraction (trafilatura or readability-lxml; check license and size, fall back to BeautifulSoup heuristics), PDF text, token cap, preserve section boundaries.
- 2.2 **Heuristic extractor**: dates, deadlines, stipends (INR / USD / EUR formats), duration, location, remote policy. Every value returns an evidence span.
- 2.3 **Cascade orchestrator** (`services/extraction_cascade.py`): T1 structured, T2 heuristic, T3 Ollama with JSON-schema-constrained output (input capped around 3k tokens), T4 Gemini on escalation only. **Field-level merge:** keep the highest-confidence evidence-valid value per field; stop escalating when required fields are satisfied or judged unknowable.
- 2.4 **Evidence validator hardening**: quote must appear in source after normalization; per-field type checks (parseable date, parseable currency); **cross-tier contradiction check**: if two tiers disagree, flag `conflict` and surface both, never silently pick one.
- 2.5 **Cache** keyed by `(content_hash, schema_version, prompt_version, model_id, tier)`; invalidate on version bump.
- 2.6 **Prompt and schema versioning** in `models/prompts/` with explicit version IDs.

**Acceptance**
- No field-level F1 regression greater than a documented threshold on the gold set (set the threshold from the Phase 0 baseline).
- LLM calls per vacancy reduced and reported with numbers.
- Cache hit test, version-bump invalidation test, conflict-flag test.
- The system runs correctly with the Ollama tier disabled and with the Gemini tier disabled.

---

### Phase 3: LLM router and quota governor

**Tasks**
- 3.1 **Router** (`services/llm_router.py`) wrapping `llm_service.py`: input is `(task, data_class, text)`; policy comes from `models/registry/routing.yaml` using the table in section 4.
- 3.2 **Governor**: token bucket per `(provider, model)` for requests/minute and tokens/minute; daily request counter; limits read from config (maintainer copies current numbers from AI Studio). **If no limits are configured, cloud calls are disabled by default.**
- 3.3 **Failure handling**: exponential backoff with jitter, honor `Retry-After`, per-model circuit breaker, fallback chain (Gemini → Ollama → `needs_review`), tasks written to `deferred_tasks` when quota is exhausted.
- 3.4 **Ledger and run summary**: calls, tokens, fallbacks, deferred count per run.
- 3.5 **Daily reset** time configurable. **UNVERIFIED:** confirm Google's reset window in AI Studio docs before relying on it.

**Acceptance**
- Governor unit tests with a fake clock (burst, refill, daily cap, circuit breaker open/half-open).
- Test proving `CANDIDATE_PROFILE` can never reach Gemini, including under misconfiguration.
- With Gemini disabled the run still completes (Ollama or `needs_review`).
- Ledger totals equal the sum of simulated calls.

---

### Phase 4: Yield-driven search loop

**Tasks**
- 4.1 **`SearchBackend` interface** with implementations: employer-registry/ATS feeds, sitemap and RSS crawling of permitted sources, and a pluggable open-web search backend. **The maintainer must decide the free web-search backend (see section 10); do not scrape search engines in violation of their terms.**
- 4.2 **Loop state** extending the existing graph state: plan, budgets (queries, fetches, LLM calls, wall time), yield metrics, round history.
- 4.3 **Yield metrics:** `valid_vacancies / queries`, `resolve_rate`, `novelty` (share of new identity keys).
- 4.4 **Reformulation:** when yield falls below a threshold, produce up to K reformulations. Deterministic templates first (title synonyms, location variants, controlled vocabulary); LLM fallback is local-first. Never repeat a query.
- 4.5 **Source allocation:** Thompson sampling with Beta priors over per-source valid-vacancy rate; persisted in `source_stats`; exploration floor so no source is starved permanently.
- 4.6 **Stop criteria:** target count reached, any budget exhausted, or N consecutive low-novelty rounds.
- 4.7 **Explainability:** the run report lists each round's query, source, outcome, and why the next action was chosen.

**Acceptance**
- Simulation tests with fake sources of known yields: allocation shifts toward high-yield sources; the loop stops on diminishing returns; budgets are never exceeded; fixed seed gives identical behavior.
- Tools available to the loop are whitelisted. The loop has no path to submission.

---

### Phase 5: Verification scoring

**Signals** (each reports polarity, evidence quote or data, confidence, weight from config):
- Apply URL domain matches employer domain or a known ATS host
- Posting hosted on a known ATS under the employer's own account
- Freshness: `datePosted`, `validThrough` expired
- Apply-link liveness (HTTP status, redirects)
- Contact email uses a free-mail domain vs. employer domain
- Requests for fees or payment
- Off-platform contact pushes (WhatsApp / Telegram links)
- Vague or unidentifiable employer
- Stipend anomalies relative to peers in the same dataset
- Near-identical text across unrelated employers (shingle or embedding similarity)
- Domain age via RDAP (**UNVERIFIED availability**; optional, cached, rate-limited)

**Tasks**
- 5.1 Implement signals as small pure functions with unit tests.
- 5.2 Aggregate into `review_level` (`low` | `medium` | `high` attention) plus the full signal list. **Not a verdict.**
- 5.3 **Liveness recheck job** (CLI): re-checks stored listings on a schedule, respects rate limits, updates `last_checked` and `status`.
- 5.4 Calibrate weights against gold `risk_label`; report precision/recall.

**Acceptance**
- Every signal has positive and negative fixtures.
- Output always includes the evidence behind each signal.
- Calibration report committed.
- UI and API wording never states that a listing is verified or fraudulent.

---

### Phase 6: Eligibility and ranking

**Tasks**
- 6.1 **Structured requirement parsing** (degree level, year of study, graduation year, work authorization, location, languages, skills), each with evidence; tri-state results (`met`, `not_met`, `unknown`).
- 6.2 **Ranking features:** skill overlap (normalized taxonomy), role similarity (local embeddings), location/remote fit, stipend, deadline urgency, source reliability, verification level. Weights in config; per-feature contribution returned with each score.
- 6.3 **Local embeddings:** sentence-transformers or Ollama embeddings, cached vectors; numpy brute-force is fine at this scale.
- 6.4 **Optional LLM judge:** top-k only, local Ollama only, off by default, rubric-based, can never override eligibility.
- 6.5 **Calibration:** synthetic candidate profiles plus maintainer-labeled pairwise preferences; report pairwise ordering accuracy.

**Acceptance**
- Eligibility never returns `met` when a required fact is missing.
- Rank explanations sum to the score (tested).
- With the judge disabled, results are fully deterministic.
- Candidate facts are confirmed to be absent from any cloud request (router test from Phase 3 still passes).

---

### Phase 7: Observability, UI, and documentation

**Tasks**
- 7.1 **Run report:** calls by tier, tokens, cache hits, fallbacks, deferred tasks, yield per round, per-source outcomes. Additive `GET /api/runs/{id}`.
- 7.2 **Structured logging** without personal data or secrets.
- 7.3 **Frontend (additive):** show the tier and evidence behind each field, verification signals, the run report, and a quota/status panel in Settings.
- 7.4 **Docs:** update `README.md`, `Project_Detail.md` (sections 4 to 11), and `docs/modular-architecture.md`. State honestly what is verified and what is `UNVERIFIED`.

**Acceptance**
- Frontend tests and build pass; no new secret exposure.
- Docs reflect measured results from the latest eval run, not aspirations.

---

## 7. Configuration reference

| Setting | Purpose | Default |
| --- | --- | --- |
| `GEMINI_API_KEY` | Cloud provider credential (backend only) | unset |
| `NEXORA_GEMINI_LIMITS` (YAML path) | RPM / TPM / RPD per model, copied from AI Studio | unset → cloud disabled |
| `NEXORA_OLLAMA_MODEL`, `NEXORA_OLLAMA_CTX` | Local model and context cap | maintainer sets |
| `NEXORA_ATS_ADAPTERS` | Enabled ATS adapters | empty |
| `NEXORA_LOCAL_PROFILE_LLM` | Allow candidate profile in **local** LLM prompts | `false` |
| `NEXORA_SEARCH_BUDGET` | Max queries, fetches, LLM calls, seconds per run | conservative |
| `NEXORA_LOW_YIELD_THRESHOLD`, `NEXORA_MAX_REFORMULATIONS` | Loop tuning | documented in config |
| `NEXORA_CLOSED_GRACE_DAYS` | Days before a vanished posting is marked closed | documented in config |
| `models/registry/routing.yaml` | Task → tier → provider routing and data-class policy | committed |

---

## 8. Testing strategy

- **Offline by default.** Fixtures for HTML, PDF, JSON-LD, ATS responses; recorded LLM outputs for replay mode.
- **Fake clock** for governor, polling, and closed-listing tests.
- **Fake providers** that raise when called, to prove "zero LLM calls" paths.
- **Property-style tests** for identity keys and normalization.
- **Simulation tests** for the search loop with synthetic sources.
- **Regression gate:** a metric drop beyond the configured threshold fails the eval run.
- **Live checks** (`UNVERIFIED` items) live in a separate opt-in script and never run in CI.

---

## 9. Metric targets

Do not invent targets before Phase 0. After the baseline, set numeric targets per metric in `docs/eval-baseline.md`. Initial proposals (adjust after measurement):

- Unsupported-claim rate: ≤ 2% of extracted fields
- No per-field F1 regression versus baseline
- LLM calls per vacancy: substantial reduction on ATS-hosted and JSON-LD pages (report the actual number)
- Zero candidate-profile leakage to cloud (hard requirement, not a target)

---

## 10. Risks and open decisions (maintainer must resolve)

1. **Free open-web search backend.** Unresolved. Options need verification for cost, terms, and stability. Until decided, rely on the employer registry, sitemaps, and RSS.
2. **Ollama hardware and model.** Determines whether tier T3 is usable. Specify GPU/RAM and model.
3. **Gemini limits.** Copy current per-model numbers from AI Studio into config.
4. **ATS endpoint terms and stability.** Verify against official vendor docs and terms before enabling any adapter live.
5. **RDAP use.** Optional; confirm availability and rate limits before depending on it.
6. **Gold-set labeling effort.** Human time required; budget a weekend for the first 60 cases.
7. **Repository license.** Unverified; avoid copying third-party code.

---

## 11. Execution checklist

- [ ] Phase 0: gold set (≥ 60 cases), runner, `docs/eval-baseline.md`
- [ ] Migrations framework and new tables
- [ ] Phase 1: JSON-LD, ATS adapters, registry, polling, identity
- [ ] Phase 2: cleaning, heuristics, cascade, validator, cache
- [ ] Phase 3: router, governor, ledger, deferred queue
- [ ] Phase 4: search backend interface, yield loop, bandit, stop criteria
- [ ] Phase 5: verification signals, recheck job, calibration
- [ ] Phase 6: requirement parsing, ranking, embeddings, optional local judge
- [ ] Phase 7: run report, UI additions, docs refresh

---

## 12. Phase report template (agents must append to `docs/upgrade-log.md`)

```text
Phase: <n> <name>
Date / commit:
Changed: <files, tables, config>
Tests added: <list>
Commands run and results: <exact commands, pass/fail>
Eval delta vs baseline: <metric: before → after>
LLM calls per vacancy: <before → after>
UNVERIFIED items: <list>
Not done / deferred: <list and why>
Questions for maintainer: <list>
```

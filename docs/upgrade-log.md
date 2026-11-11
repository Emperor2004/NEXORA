# NEXORA Upgrade Log

## Phase: 0 Baseline and evaluation harness

Date / commit: 2026-11-11 / starting revision `b6ba5f2` (working tree changes are uncommitted)

Changed: Added gold-case JSON Schema; deterministic replay metrics and runner;
opt-in public snapshot capture with explicit network flag; additive SQLite
version 3 SQL migration with `schema_migrations` tracking and `eval_runs`
record method; baseline-pending report; quality runner and documentation
updates. No opportunity/application rows are rewritten. No API routes or
response schemas changed.

Tests added: `backend/tests/test_evaluation_harness.py` covers conservative
normalization, field and evidence metrics, 60-case/source-strata gating,
deterministic replay persistence/migration, schema-file exclusion, explicit
network opt-in, and tracking-parameter removal.

Commands run and results:

- From `backend/`: `\.venv\Scripts\python.exe -m unittest tests.test_evaluation_harness -v` — PASS, 7 tests.
- From repository root: `& 'C:\Users\pandi\.cache\codex-runtimes\codex-primary-runtime\dependencies\native\powershell\pwsh.exe' -File scripts\quality\run-all-tests.ps1` — PASS. 65 backend unit tests, all focused offline backend regression groups, model config and fixture integrity checks passed; frontend production build passed; 5 frontend test files / 9 tests passed.

Eval delta vs baseline: Not available. This phase creates the evaluation
harness; the accuracy baseline is **not established** because no maintainer-
labeled cases are present. Existing synthetic evidence fixtures are not used as
ground truth. No improvement claim is made.

LLM calls per vacancy: Not measured on the repository because no gold cases
exist. The case format and replay report accept maintainer-recorded call counts;
the replay itself makes zero LLM calls.

UNVERIFIED items: Live snapshot capture and source permissions/terms have not
been exercised or reviewed. The gold schema, metric implementation, and replay
logic are covered by offline tests; broader metric validity on real labeled
vacancies remains unverified.

Not done / deferred: The required 60 human-labeled cases stratified across ATS,
university, government, employer-site, and job-board/PDF sources; baseline
metrics/report; manual review of captured snapshot content. These require
maintainer labeling and review. No live network call was made.

Questions for maintainer: Please supply or review the first 60 gold cases and
confirm the desired labeling convention for `is_open_label` and `risk_label`
before treating a replay as the project baseline.

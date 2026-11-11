# Repository scripts

All scripts resolve paths from their own location. They do not delete local
databases, discovery output, or model artifacts.

## Local development

- `setup/check-prerequisites.ps1` checks Python, Node, npm, and reports whether
  the backend virtual environment is installed.
- `setup/verify-environment.ps1` checks local configuration and model files.
- `setup/setup-backend.ps1` creates `backend/.venv` when needed and installs
  `backend/requirements.txt`.
- `setup/setup-frontend.ps1` installs frontend dependencies.
- `dev/start-backend.ps1` starts FastAPI at `http://127.0.0.1:8000`.
- `dev/start-frontend.ps1` starts Vite at `http://127.0.0.1:5173`.
- `dev/start-nexora.ps1` opens both local servers and records their process
  IDs in ignored `.nexora-dev/` state. `dev/stop-nexora.ps1` stops only those
  recorded server processes after checking their command lines.
- New configurations use Gemini first with Ollama as the local fallback.
  Ollama is loaded only on demand and local requests are serialized by default.
  Explicit provider settings in an existing `.env` remain authoritative.

## Model checks

Run from the repository root:

```powershell
backend\.venv\Scripts\python.exe scripts\models\validate-model-config.py
backend\.venv\Scripts\python.exe scripts\models\evaluate-fixtures.py
```

The fixture tool checks source/evidence consistency. It does not call a model
and makes no accuracy claim.

## Quality checks

`quality/run-backend-tests.ps1` runs isolated `unittest` coverage for the
modular workflow services, provider routing, local concurrency, fallback,
privacy policies, and provider health, plus focused offline regression scripts
for agent contracts, the workflow pipeline, multi-source discovery, extraction,
and LinkedIn metadata parsing. It excludes live-network checks and an API
TestClient scenario that currently stalls on Windows. `quality/run-frontend-tests.ps1`
builds and runs frontend unit tests. Temporary files and npm cache go to
ignored `data/cache/` on the project drive. `quality/run-all-tests.ps1` runs
both suites plus model metadata and fixture-integrity checks.

## Evaluation replay and snapshots

`quality/run-eval.ps1` replays maintainer-labeled `*.case.json` cases in
`models/evaluations/gold/` using their recorded predictions; it does not call an
LLM. It writes JSON and Markdown reports under ignored `data/eval/` and records
the run in the additive SQLite `eval_runs` table. A result is marked eligible
for a baseline only with at least 60 cases spanning ATS, university,
government, employer-site, and job-board/PDF sources. The report measures that
labeled set, not all live vacancies.

`backend/scripts/snapshot_page.py` is a separate, opt-in live-network tool. It
requires `--allow-network` and `--source-permission-reviewed`, accepts only
HTTPS public destinations, saves a bounded HTML/PDF snapshot and hash, and
strips common tracking parameters from recorded URLs. Review source terms,
permissions, and captured output; live
retrieval behavior remains `UNVERIFIED` until reviewed. Snapshot capture does
not label a case or establish ground truth. See `docs/eval-baseline.md` and
`models/evaluations/gold/case.schema.json`.

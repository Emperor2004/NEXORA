# Model configuration and evaluation data

The registry records NEXORA's new-configuration defaults: Gemini as the
cloud-first provider and Ollama with `qwen2.5:3b` as an optional local fallback.
Explicit values in an existing `backend/.env` file remain authoritative. Local
models are accessed on demand with a default concurrency of one, 2048-token
context, 128-token batch, and unload-after-task behavior. The backend remains
the runtime source of truth; these YAML files document compatible model
profiles and are validated by `scripts/models/validate-model-config.py`.

The discovery planner sends the user's brief to Gemini only when the per-run
cloud-processing consent is enabled. Public vacancy source text may be sent to
Gemini for extraction. Candidate profile fields are used only by local
eligibility and ranking services and are never included in model prompts.

Prompts exist only for the two currently integrated LLM roles. Their files
are loaded by the backend using paths relative to the repository, and the
prompt SHA-256 is recorded in the agent run when a provider is called.

Evaluation cases are synthetic. `scripts/models/evaluate-fixtures.py` checks
fixture integrity only; it does not invoke models or report model accuracy.
Do not put candidate personal information, credentials, model weights, or
downloaded provider caches in this directory.

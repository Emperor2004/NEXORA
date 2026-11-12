-- Migration 006: LLM Usage Ledger and Deferred Tasks Queue

CREATE TABLE IF NOT EXISTS llm_usage_ledger (
    id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    task TEXT NOT NULL,
    data_class TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    latency_ms INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_llm_ledger_ts ON llm_usage_ledger(ts);
CREATE INDEX IF NOT EXISTS idx_llm_ledger_provider ON llm_usage_ledger(provider, model);

CREATE TABLE IF NOT EXISTS deferred_tasks (
    id TEXT PRIMARY KEY,
    task_type TEXT NOT NULL,
    payload_ref TEXT NOT NULL,
    reason TEXT NOT NULL,
    not_before TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
);

CREATE INDEX IF NOT EXISTS idx_deferred_tasks_status ON deferred_tasks(status, not_before);


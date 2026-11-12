-- Migration 005: Extraction Cache table

CREATE TABLE IF NOT EXISTS extraction_cache (
    content_hash TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    model_id TEXT NOT NULL,
    tier TEXT NOT NULL,
    output_json TEXT NOT NULL,
    evidence_ok INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    PRIMARY KEY (content_hash, schema_version, prompt_version, model_id, tier)
);

CREATE INDEX IF NOT EXISTS idx_extraction_cache_hash ON extraction_cache(content_hash);


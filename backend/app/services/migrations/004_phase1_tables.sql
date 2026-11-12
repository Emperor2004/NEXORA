-- Migration 004: Phase 1 Structured-Source Tier tables and identity key

CREATE TABLE IF NOT EXISTS employers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    canonical_domain TEXT NOT NULL,
    ats_type TEXT NOT NULL DEFAULT '',
    ats_token TEXT NOT NULL DEFAULT '',
    first_seen TEXT NOT NULL,
    last_polled TEXT,
    poll_status TEXT NOT NULL DEFAULT 'unpolled'
);

CREATE INDEX IF NOT EXISTS idx_employers_domain ON employers(canonical_domain);
CREATE INDEX IF NOT EXISTS idx_employers_ats ON employers(ats_type, ats_token);

CREATE TABLE IF NOT EXISTS posting_snapshots (
    id TEXT PRIMARY KEY,
    identity_key TEXT NOT NULL,
    source_type TEXT NOT NULL,
    url TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    http_status INTEGER NOT NULL DEFAULT 200,
    raw_ref TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_posting_snapshots_identity ON posting_snapshots(identity_key);
CREATE INDEX IF NOT EXISTS idx_posting_snapshots_hash ON posting_snapshots(content_hash);


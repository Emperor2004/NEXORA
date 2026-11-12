-- Migration 007: Source Stats table for Bandit Allocation

CREATE TABLE IF NOT EXISTS source_stats (
    source_id TEXT PRIMARY KEY,
    queries INTEGER NOT NULL DEFAULT 0,
    resolved INTEGER NOT NULL DEFAULT 0,
    valid_vacancies INTEGER NOT NULL DEFAULT 0,
    failures INTEGER NOT NULL DEFAULT 0,
    alpha REAL NOT NULL DEFAULT 1.0,
    beta REAL NOT NULL DEFAULT 1.0,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_source_stats_yield ON source_stats(valid_vacancies, queries);


CREATE TABLE IF NOT EXISTS eval_runs (
    id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    git_sha TEXT NOT NULL DEFAULT '',
    config_json TEXT NOT NULL,
    metrics_json TEXT NOT NULL
);

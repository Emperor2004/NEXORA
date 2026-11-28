CREATE TABLE IF NOT EXISTS application_notifications (
    id TEXT PRIMARY KEY,
    application_id TEXT NOT NULL REFERENCES applications(id),
    submission_attempt_id TEXT NOT NULL REFERENCES application_submission_attempts(id),
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL,
    read_at TEXT,
    UNIQUE(submission_attempt_id, kind)
);
CREATE INDEX IF NOT EXISTS idx_application_notifications_unread
    ON application_notifications(read_at, created_at DESC);

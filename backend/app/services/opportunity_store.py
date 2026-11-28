import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.services.search_service import normalize_url


APPLICATION_TRANSITIONS = {
    "interested": {"preparing", "withdrawn"},
    "preparing": {"prepared", "withdrawn"},
    "prepared": {"awaiting_approval", "preparing", "withdrawn"},
    "awaiting_approval": {"approved", "prepared", "withdrawn"},
    "approved": {"submitted", "submission_failed", "confirmation_unavailable", "prepared"},
    "submission_failed": {"approved", "awaiting_approval", "prepared", "withdrawn"},
    "confirmation_unavailable": {"submitted", "submission_failed", "withdrawn"},
    "submitted": {"interview", "rejected", "withdrawn"},
    "interview": {"offered", "rejected", "withdrawn"},
    "offered": {"accepted", "rejected", "withdrawn"},
    "accepted": set(),
    "rejected": set(),
    "withdrawn": set(),
}

SCHEMA_VERSION = 8
MIGRATIONS = {
    1: (
        """CREATE TABLE IF NOT EXISTS opportunities (
            id TEXT PRIMARY KEY,
            canonical_key TEXT NOT NULL UNIQUE,
            title TEXT,
            organization TEXT,
            source_url TEXT NOT NULL,
            record_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS applications (
            id TEXT PRIMARY KEY,
            opportunity_id TEXT NOT NULL REFERENCES opportunities(id),
            status TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS application_status_events (
            id TEXT PRIMARY KEY,
            application_id TEXT NOT NULL REFERENCES applications(id),
            old_status TEXT,
            new_status TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            changed_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_applications_opportunity ON applications(opportunity_id)",
        "CREATE INDEX IF NOT EXISTS idx_applications_status ON applications(status)",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_applications_opportunity ON applications(opportunity_id)",
    ),
    2: (
        """CREATE TABLE IF NOT EXISTS candidate_facts (
            fact_key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            verification_status TEXT NOT NULL,
            source_label TEXT NOT NULL DEFAULT '',
            evidence_quote TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS application_preparations (
            id TEXT PRIMARY KEY,
            application_id TEXT NOT NULL REFERENCES applications(id),
            revision INTEGER NOT NULL,
            payload_digest TEXT NOT NULL,
            documents_json TEXT NOT NULL,
            form_mapping_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            UNIQUE(application_id, revision)
        )""",
        """CREATE TABLE IF NOT EXISTS application_approvals (
            id TEXT PRIMARY KEY,
            application_id TEXT NOT NULL REFERENCES applications(id),
            preparation_id TEXT NOT NULL REFERENCES application_preparations(id),
            payload_digest TEXT NOT NULL,
            approved_at TEXT NOT NULL,
            UNIQUE(application_id, preparation_id)
        )""",
        """CREATE TABLE IF NOT EXISTS application_submission_attempts (
            id TEXT PRIMARY KEY,
            application_id TEXT NOT NULL REFERENCES applications(id),
            preparation_id TEXT NOT NULL REFERENCES application_preparations(id),
            attempt_number INTEGER NOT NULL,
            status TEXT NOT NULL,
            application_url TEXT NOT NULL,
            evidence_json TEXT NOT NULL DEFAULT '{}',
            failure_reason TEXT NOT NULL DEFAULT '',
            started_at TEXT NOT NULL,
            completed_at TEXT,
            UNIQUE(application_id, attempt_number)
        )""",
        "CREATE INDEX IF NOT EXISTS idx_preparations_application ON application_preparations(application_id, revision DESC)",
        "CREATE INDEX IF NOT EXISTS idx_submission_attempts_application ON application_submission_attempts(application_id, attempt_number DESC)",
    ),
}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class LocalOpportunityStore:
    """Small local SQLite store for reviewed opportunities and application history."""

    def __init__(self, path=None):
        configured = path or os.getenv("NEXORA_DB_PATH")
        self.path = Path(configured) if configured else (
            Path(__file__).resolve().parents[2] / "data" / "nexora.sqlite3"
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self):
        with self._connect() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"Database schema version {version} is newer than supported "
                    f"version {SCHEMA_VERSION}. Upgrade NEXORA before opening this database."
                )
            connection.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                migration_name TEXT NOT NULL,
                checksum TEXT NOT NULL,
                recorded_at TEXT NOT NULL
            )""")
            for legacy_version in range(1, version + 1):
                connection.execute(
                    "INSERT OR IGNORE INTO schema_migrations VALUES (?, ?, ?, ?)",
                    (legacy_version, f"legacy_v{legacy_version}", "legacy-existing",
                     datetime.now(timezone.utc).isoformat()),
                )
            while version < SCHEMA_VERSION:
                next_version = version + 1
                if next_version == 3:
                    migration_path = Path(__file__).with_name("migrations") / "003_eval_runs.sql"
                    migration_sql = migration_path.read_text(encoding="utf-8")
                    migration = tuple(statement.strip() for statement in migration_sql.split(";")
                                      if statement.strip())
                    migration_name = migration_path.name
                    checksum = hashlib.sha256(migration_sql.encode("utf-8")).hexdigest()
                elif next_version == 4:
                    migration_path = Path(__file__).with_name("migrations") / "004_phase1_tables.sql"
                    migration_sql = migration_path.read_text(encoding="utf-8")
                    migration = tuple(statement.strip() for statement in migration_sql.split(";")
                                      if statement.strip())
                    migration_name = migration_path.name
                    checksum = hashlib.sha256(migration_sql.encode("utf-8")).hexdigest()
                elif next_version == 5:
                    migration_path = Path(__file__).with_name("migrations") / "005_extraction_cache.sql"
                    migration_sql = migration_path.read_text(encoding="utf-8")
                    migration = tuple(statement.strip() for statement in migration_sql.split(";")
                                      if statement.strip())
                    migration_name = migration_path.name
                    checksum = hashlib.sha256(migration_sql.encode("utf-8")).hexdigest()
                elif next_version == 6:
                    migration_path = Path(__file__).with_name("migrations") / "006_phase3_tables.sql"
                    migration_sql = migration_path.read_text(encoding="utf-8")
                    migration = tuple(statement.strip() for statement in migration_sql.split(";")
                                      if statement.strip())
                    migration_name = migration_path.name
                    checksum = hashlib.sha256(migration_sql.encode("utf-8")).hexdigest()
                elif next_version == 7:
                    migration_path = Path(__file__).with_name("migrations") / "007_source_stats.sql"
                    migration_sql = migration_path.read_text(encoding="utf-8")
                    migration = tuple(statement.strip() for statement in migration_sql.split(";")
                                      if statement.strip())
                    migration_name = migration_path.name
                    checksum = hashlib.sha256(migration_sql.encode("utf-8")).hexdigest()
                elif next_version == 8:
                    migration_path = Path(__file__).with_name("migrations") / "008_application_notifications.sql"
                    migration_sql = migration_path.read_text(encoding="utf-8")
                    migration = tuple(statement.strip() for statement in migration_sql.split(";")
                                      if statement.strip())
                    migration_name = migration_path.name
                    checksum = hashlib.sha256(migration_sql.encode("utf-8")).hexdigest()
                else:
                    migration = MIGRATIONS.get(next_version)
                    migration_name = f"inline_v{next_version}"
                    checksum = hashlib.sha256(";\n".join(migration or ()).encode("utf-8")).hexdigest()
                if migration is None:
                    raise RuntimeError(
                        f"No database migration is registered for version {next_version}."
                    )
                for statement in migration:
                    connection.execute(statement)
                connection.execute(
                    "INSERT INTO schema_migrations VALUES (?, ?, ?, ?)",
                    (next_version, migration_name, checksum,
                     datetime.now(timezone.utc).isoformat()),
                )
                connection.execute(f"PRAGMA user_version = {next_version}")
                version = next_version

    @staticmethod
    def _identity(record):
        use_v2_identity = os.getenv("NEXORA_IDENTITY_RESOLVER_V2", "false").lower() == "true"
        if use_v2_identity:
            try:
                from app.services.identity_resolver import compute_identity_key
                extraction = record.get("extraction", {})
                source = record.get("source", {})
                apply_url = source.get("url") or extraction.get("apply_url")
                key = compute_identity_key(
                    employer=extraction.get("organization"),
                    title=extraction.get("opportunity_title"),
                    location=extraction.get("location"),
                    apply_url=apply_url,
                )
                source_url = normalize_url(source.get("url", ""))
                return key[:24], key, source_url
            except Exception:
                pass

        source = record.get("source", {})
        extraction = record.get("extraction", {})
        source_url = normalize_url(source.get("url", ""))
        canonical_key = source_url or "|".join(
            str(extraction.get(field, "") or "").strip().casefold()
            for field in ("opportunity_title", "organization", "location")
        )
        if not canonical_key.strip("|"):
            canonical_key = hashlib.sha256(_json(record).encode("utf-8")).hexdigest()
        opportunity_id = hashlib.sha256(
            canonical_key.encode("utf-8")
        ).hexdigest()[:24]
        return opportunity_id, canonical_key, source_url

    def save_opportunity(self, record):
        opportunity_id, canonical_key, source_url = self._identity(record)
        extraction = record.get("extraction", {})
        timestamp = _now()
        with self._connect() as connection:
            connection.execute("""
                INSERT INTO opportunities
                    (id, canonical_key, title, organization, source_url,
                     record_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(canonical_key) DO UPDATE SET
                    title=excluded.title,
                    organization=excluded.organization,
                    source_url=excluded.source_url,
                    record_json=excluded.record_json,
                    updated_at=excluded.updated_at
            """, (
                opportunity_id,
                canonical_key,
                extraction.get("opportunity_title"),
                extraction.get("organization"),
                source_url or record.get("source", {}).get("url", ""),
                _json(record),
                timestamp,
                timestamp,
            ))
            stored = connection.execute(
                "SELECT id FROM opportunities WHERE canonical_key = ?",
                (canonical_key,),
            ).fetchone()
        return stored["id"]

    @staticmethod
    def _opportunity_row(row):
        if row is None:
            return None
        return {
            "opportunity_id": row["id"],
            "title": row["title"],
            "organization": row["organization"],
            "source_url": row["source_url"],
            **json.loads(row["record_json"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def get_opportunity(self, opportunity_id):
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM opportunities WHERE id = ?",
                (opportunity_id,),
            ).fetchone()
        return self._opportunity_row(row)

    def list_opportunities(self, limit=50, offset=0):
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM opportunities ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        return [self._opportunity_row(row) for row in rows]

    def create_application(self, opportunity_id, notes=""):
        application_id = None
        timestamp = _now()
        with self._connect() as connection:
            if not connection.execute(
                "SELECT 1 FROM opportunities WHERE id = ?", (opportunity_id,)
            ).fetchone():
                raise KeyError("Opportunity not found")
            existing = connection.execute(
                "SELECT id FROM applications WHERE opportunity_id = ?",
                (opportunity_id,),
            ).fetchone()
            if existing:
                application_id = existing["id"]
            else:
                application_id = uuid4().hex
                connection.execute("""
                    INSERT INTO applications
                        (id, opportunity_id, status, notes, created_at, updated_at)
                    VALUES (?, ?, 'interested', ?, ?, ?)
                """, (application_id, opportunity_id, notes, timestamp, timestamp))
                connection.execute("""
                    INSERT INTO application_status_events
                        (id, application_id, old_status, new_status, note, changed_at)
                    VALUES (?, ?, NULL, 'interested', ?, ?)
                """, (uuid4().hex, application_id, "Application tracking started", timestamp))
        return self.get_application(application_id)

    def get_application(self, application_id):
        with self._connect() as connection:
            row = connection.execute("""
                SELECT a.*, o.title AS opportunity_title,
                       o.organization AS opportunity_organization
                FROM applications a
                JOIN opportunities o ON o.id = a.opportunity_id
                WHERE a.id = ?
            """, (application_id,)).fetchone()
            events = connection.execute("""
                SELECT old_status, new_status, note, changed_at
                FROM application_status_events
                WHERE application_id = ? ORDER BY changed_at, id
            """, (application_id,)).fetchall()
        if row is None:
            return None
        result = dict(row)
        result["history"] = [dict(event) for event in events]
        return result

    def list_applications(self, limit=50, offset=0):
        with self._connect() as connection:
            ids = connection.execute(
                "SELECT id FROM applications ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        return [self.get_application(row["id"]) for row in ids]

    def update_application(self, application_id, new_status, note=""):
        timestamp = _now()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT status, notes FROM applications WHERE id = ?",
                (application_id,),
            ).fetchone()
            if row is None:
                raise KeyError("Application not found")
            old_status = row["status"]
            if new_status == "submitted":
                raise ValueError(
                    "Applications can be marked submitted only with reliable submission evidence."
                )
            if new_status != old_status and new_status not in APPLICATION_TRANSITIONS[old_status]:
                raise ValueError(
                    f"Invalid application status transition: {old_status} -> {new_status}"
                )
            connection.execute(
                "UPDATE applications SET status = ?, notes = ?, updated_at = ? WHERE id = ?",
                (new_status, note or row["notes"], timestamp, application_id),
            )
            if new_status != old_status:
                connection.execute("""
                    INSERT INTO application_status_events
                        (id, application_id, old_status, new_status, note, changed_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (uuid4().hex, application_id, old_status, new_status, note, timestamp))
        return self.get_application(application_id)

    def save_candidate_fact(self, fact_key, value, *, verified, source_label="", evidence_quote=""):
        timestamp = _now()
        status = "user_confirmed" if verified else "unverified"
        with self._connect() as connection:
            connection.execute("""
                INSERT INTO candidate_facts
                    (fact_key, value_json, verification_status, source_label,
                     evidence_quote, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(fact_key) DO UPDATE SET
                    value_json=excluded.value_json,
                    verification_status=excluded.verification_status,
                    source_label=excluded.source_label,
                    evidence_quote=excluded.evidence_quote,
                    updated_at=excluded.updated_at
            """, (fact_key, _json(value), status, source_label, evidence_quote, timestamp))

    def list_candidate_facts(self, *, verified_only=False):
        query = "SELECT * FROM candidate_facts"
        parameters = ()
        if verified_only:
            query += " WHERE verification_status = 'user_confirmed'"
        query += " ORDER BY fact_key"
        with self._connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [{
            "fact_key": row["fact_key"],
            "value": json.loads(row["value_json"]),
            "verification_status": row["verification_status"],
            "source_label": row["source_label"],
            "evidence_quote": row["evidence_quote"],
            "updated_at": row["updated_at"],
        } for row in rows]

    def save_preparation(self, application_id, payload_digest, documents, form_mapping=None):
        timestamp = _now()
        with self._connect() as connection:
            if not connection.execute(
                "SELECT 1 FROM applications WHERE id = ?", (application_id,)
            ).fetchone():
                raise KeyError("Application not found")
            revision = connection.execute(
                "SELECT COALESCE(MAX(revision), 0) + 1 FROM application_preparations WHERE application_id = ?",
                (application_id,),
            ).fetchone()[0]
            preparation_id = uuid4().hex
            connection.execute("""
                INSERT INTO application_preparations
                    (id, application_id, revision, payload_digest, documents_json,
                     form_mapping_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (preparation_id, application_id, revision, payload_digest,
                  _json(documents), _json(form_mapping or {}), timestamp))
        return self.get_preparation(preparation_id)

    def get_preparation(self, preparation_id):
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM application_preparations WHERE id = ?", (preparation_id,)
            ).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"], "application_id": row["application_id"],
            "revision": row["revision"], "payload_digest": row["payload_digest"],
            "documents": json.loads(row["documents_json"]),
            "form_mapping": json.loads(row["form_mapping_json"]),
            "created_at": row["created_at"],
        }

    def latest_preparation(self, application_id):
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id FROM application_preparations WHERE application_id = ? ORDER BY revision DESC LIMIT 1",
                (application_id,),
            ).fetchone()
        return self.get_preparation(row["id"]) if row else None

    def approve_preparation(self, application_id, preparation_id, payload_digest):
        approval_id = uuid4().hex
        approved_at = _now()
        with self._connect() as connection:
            preparation = connection.execute("""
                SELECT payload_digest FROM application_preparations
                WHERE id = ? AND application_id = ?
            """, (preparation_id, application_id)).fetchone()
            if not preparation or preparation["payload_digest"] != payload_digest:
                raise ValueError("Approval must match the current prepared application content.")
            connection.execute("""
                INSERT INTO application_approvals
                    (id, application_id, preparation_id, payload_digest, approved_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(application_id, preparation_id) DO UPDATE SET
                    payload_digest=excluded.payload_digest,
                    approved_at=excluded.approved_at
            """, (approval_id, application_id, preparation_id, payload_digest, approved_at))
            approval_id = connection.execute("""
                SELECT id FROM application_approvals
                WHERE application_id = ? AND preparation_id = ?
            """, (application_id, preparation_id)).fetchone()["id"]
        return {"id": approval_id, "application_id": application_id,
                "preparation_id": preparation_id, "payload_digest": payload_digest,
                "approved_at": approved_at}

    def get_approval(self, application_id, preparation_id):
        with self._connect() as connection:
            row = connection.execute("""
                SELECT * FROM application_approvals
                WHERE application_id = ? AND preparation_id = ?
                ORDER BY approved_at DESC LIMIT 1
            """, (application_id, preparation_id)).fetchone()
        return dict(row) if row else None

    def create_submission_attempt(self, application_id, preparation_id, application_url):
        timestamp = _now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            prior = connection.execute("""
                SELECT application_id, status, application_url
                FROM application_submission_attempts
                WHERE status IN ('in_progress', 'submitted', 'confirmation_unavailable')
            """).fetchall()
            normalized_url = normalize_url(application_url)
            if any(
                normalize_url(row["application_url"]) == normalized_url
                and (row["application_id"] != application_id or row["status"] == "in_progress")
                for row in prior
            ):
                raise ValueError("A matching submission already exists or is being processed.")
            attempt = connection.execute(
                "SELECT COALESCE(MAX(attempt_number), 0) + 1 FROM application_submission_attempts WHERE application_id = ?",
                (application_id,),
            ).fetchone()[0]
            attempt_id = uuid4().hex
            connection.execute("""
                INSERT INTO application_submission_attempts
                    (id, application_id, preparation_id, attempt_number, status,
                     application_url, started_at)
                VALUES (?, ?, ?, ?, 'in_progress', ?, ?)
            """, (attempt_id, application_id, preparation_id, attempt, application_url, timestamp))
        return {"id": attempt_id, "application_id": application_id,
                "preparation_id": preparation_id, "attempt_number": attempt,
                "status": "in_progress", "application_url": application_url,
                "started_at": timestamp}

    def finish_submission_attempt(self, attempt_id, status, *, evidence=None, failure_reason=""):
        if status not in {"submitted", "submission_failed", "confirmation_unavailable"}:
            raise ValueError("Invalid terminal submission-attempt status.")
        timestamp = _now()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT application_id, preparation_id FROM application_submission_attempts WHERE id = ?",
                (attempt_id,),
            ).fetchone()
            if not row:
                raise KeyError("Submission attempt not found")
            if status == "submitted":
                if not evidence or not any(
                    isinstance(evidence.get(field), str) and evidence[field].strip()
                    for field in ("confirmation_reference", "confirmation_text")
                ):
                    raise ValueError("Reliable confirmation evidence is required to mark submitted.")
                approved = connection.execute("""
                    SELECT p.payload_digest, a.payload_digest AS approved_digest,
                           app.status AS application_status
                    FROM application_preparations p
                    JOIN application_approvals a
                      ON a.application_id = p.application_id AND a.preparation_id = p.id
                    JOIN applications app ON app.id = p.application_id
                    WHERE p.id = ? AND p.application_id = ?
                """, (row["preparation_id"], row["application_id"])).fetchone()
                if (not approved or approved["application_status"] != "approved"
                        or approved["payload_digest"] != approved["approved_digest"]):
                    raise ValueError("A current explicit approval is required before submission confirmation.")
            connection.execute("""
                UPDATE application_submission_attempts
                SET status = ?, evidence_json = ?, failure_reason = ?, completed_at = ?
                WHERE id = ?
            """, (status, _json(evidence or {}), failure_reason, timestamp, attempt_id))
            if status == "submitted":
                app_row = connection.execute(
                    "SELECT a.status, o.title, o.organization FROM applications a "
                    "JOIN opportunities o ON o.id = a.opportunity_id WHERE a.id = ?",
                    (row["application_id"],),
                ).fetchone()
                old_status = app_row["status"]
                connection.execute(
                    "UPDATE applications SET status = 'submitted', updated_at = ? WHERE id = ?",
                    (timestamp, row["application_id"]),
                )
                if old_status != "submitted":
                    connection.execute("""
                        INSERT INTO application_status_events
                            (id, application_id, old_status, new_status, note, changed_at)
                        VALUES (?, ?, ?, 'submitted', ?, ?)
                    """, (uuid4().hex, row["application_id"], old_status,
                          "Submission confirmed; evidence recorded", timestamp))
                    role = app_row["title"] or "Application"
                    employer = app_row["organization"]
                    notification_id = uuid4().hex
                    connection.execute("""
                        INSERT INTO application_notifications
                            (id, application_id, submission_attempt_id, kind,
                             title, message, created_at)
                        VALUES (?, ?, ?, 'application_submitted', ?, ?, ?)
                    """, (
                        notification_id,
                        row["application_id"],
                        attempt_id,
                        f"Application submitted: {role}",
                        f"A portal confirmation was recorded{f' from {employer}' if employer else ''}.",
                        timestamp,
                    ))
            elif status in {"submission_failed", "confirmation_unavailable"}:
                app_row = connection.execute(
                    "SELECT status FROM applications WHERE id = ?", (row["application_id"],)
                ).fetchone()
                old_status = app_row["status"]
                if old_status != status:
                    connection.execute(
                        "UPDATE applications SET status = ?, updated_at = ? WHERE id = ?",
                        (status, timestamp, row["application_id"]),
                    )
                    connection.execute("""
                        INSERT INTO application_status_events
                            (id, application_id, old_status, new_status, note, changed_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (uuid4().hex, row["application_id"], old_status, status,
                          failure_reason or status.replace("_", " "), timestamp))
            result = connection.execute(
                "SELECT * FROM application_submission_attempts WHERE id = ?", (attempt_id,)
            ).fetchone()
        attempt_record = dict(result)
        attempt_record["evidence"] = json.loads(attempt_record.pop("evidence_json"))
        return attempt_record

    def list_submission_attempts(self, application_id):
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT * FROM application_submission_attempts
                WHERE application_id = ? ORDER BY attempt_number
            """, (application_id,)).fetchall()
        results = []
        for row in rows:
            item = dict(row)
            item["evidence"] = json.loads(item.pop("evidence_json"))
            results.append(item)
        return results

    def list_application_notifications(self, *, limit=20, unread_only=False):
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        query = "SELECT * FROM application_notifications"
        if unread_only:
            query += " WHERE read_at IS NULL"
        query += " ORDER BY created_at DESC LIMIT ?"
        with self._connect() as connection:
            rows = connection.execute(query, (limit,)).fetchall()
        return [dict(row) for row in rows]

    def mark_application_notification_read(self, notification_id):
        timestamp = _now()
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE application_notifications SET read_at = COALESCE(read_at, ?) WHERE id = ?",
                (timestamp, notification_id),
            )
            if cursor.rowcount == 0:
                return None
            row = connection.execute(
                "SELECT * FROM application_notifications WHERE id = ?", (notification_id,)
            ).fetchone()
        return dict(row)

    def has_duplicate_submission(self, application_id, application_url):
        normalized_url = normalize_url(application_url)
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT s.application_id, s.status, s.application_url
                FROM application_submission_attempts s
                WHERE s.status IN ('in_progress', 'submitted', 'confirmation_unavailable')
            """).fetchall()
        return any(
            row["application_id"] != application_id
            and normalize_url(row["application_url"]) == normalized_url
            for row in rows
        )

    def save_eval_run(self, metrics, *, config=None, git_sha="", run_id=None, timestamp=None):
        """Persist one replay report without modifying existing application data."""
        run_id = run_id or uuid4().hex
        timestamp = timestamp or _now()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO eval_runs (id, ts, git_sha, config_json, metrics_json) VALUES (?, ?, ?, ?, ?)",
                (run_id, timestamp, git_sha, _json(config or {}), _json(metrics)),
            )
        return {"id": run_id, "ts": timestamp, "git_sha": git_sha,
                "config": config or {}, "metrics": metrics}

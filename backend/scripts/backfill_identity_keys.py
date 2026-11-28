"""Backfill migration script to update opportunities with deterministic identity keys.

Usage:
    python backend/scripts/backfill_identity_keys.py [--db PATH] [--dry-run]
"""

import argparse
import json
import logging
from pathlib import Path

from app.services.identity_resolver import compute_identity_key
from app.services.opportunity_store import LocalOpportunityStore

logger = logging.getLogger("nexora.backfill_identity")


def backfill_identity_keys(store: LocalOpportunityStore, dry_run: bool = False) -> int:
    """Migrate existing opportunities to deterministic identity keys from identity_resolver."""
    updated_count = 0
    with store._connect() as conn:
        rows = conn.execute("SELECT id, canonical_key, title, organization, source_url, record_json FROM opportunities").fetchall()
        for row in rows:
            record_id = row["id"]
            old_key = row["canonical_key"]
            try:
                record = json.loads(row["record_json"])
            except Exception:
                record = {}
            extraction = record.get("extraction", {})
            employer = extraction.get("organization") or row["organization"]
            title = extraction.get("opportunity_title") or row["title"]
            location = extraction.get("location")
            apply_url = row["source_url"] or extraction.get("apply_url")

            new_key = compute_identity_key(
                employer=employer,
                title=title,
                location=location,
                apply_url=apply_url,
            )

            if new_key != old_key:
                updated_count += 1
                if not dry_run:
                    record["identity_key"] = new_key
                    conn.execute(
                        "UPDATE opportunities SET canonical_key = ?, record_json = ? WHERE id = ?",
                        (new_key, json.dumps(record), record_id)
                    )

    return updated_count


def main():
    parser = argparse.ArgumentParser(description="Backfill opportunity identity keys")
    parser.add_argument("--db", type=Path, default=None, help="Path to SQLite database")
    parser.add_argument("--dry-run", action="store_true", help="Report count without modifying database")
    args = parser.parse_args()

    store = LocalOpportunityStore(args.db) if args.db else LocalOpportunityStore()
    count = backfill_identity_keys(store, dry_run=args.dry_run)
    action = "Identified for update" if args.dry_run else "Successfully migrated"
    print(f"{action} {count} opportunity record(s).")


if __name__ == "__main__":
    main()


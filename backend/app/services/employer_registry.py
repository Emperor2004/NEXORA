"""Employer registry, feed polling, diffing, and snapshot persistence.

All ATS polling runs make ZERO LLM calls.
"""

import hashlib
import json
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from app.services.ats.registry import detect_ats, get_enabled_adapters
from app.services.identity_resolver import compute_identity_key
from app.services.opportunity_store import LocalOpportunityStore

logger = logging.getLogger("nexora.employer_registry")

SEEDS_PATH = Path(__file__).resolve().parents[3] / "data" / "seeds" / "employers.yaml"


class EmployerRegistry:
    def __init__(self, store: Optional[LocalOpportunityStore] = None):
        self.store = store or LocalOpportunityStore()

    def load_seeds(self, seeds_file: Optional[Path] = None) -> int:
        path = seeds_file or SEEDS_PATH
        if not path.is_file():
            return 0
        content = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        added = 0
        now = datetime.now(timezone.utc).isoformat()
        with self.store._connect() as conn:
            for item in content:
                domain = item.get("canonical_domain", "").strip().lower()
                ats_type = item.get("ats_type", "").strip().lower()
                ats_token = item.get("ats_token", "").strip()
                name = item.get("name", "").strip()
                if not domain or not name:
                    continue
                emp_id = hashlib.sha256(f"{name}|{domain}".encode("utf-8")).hexdigest()[:16]
                existing = conn.execute("SELECT id FROM employers WHERE id = ?", (emp_id,)).fetchone()
                if not existing:
                    conn.execute(
                        "INSERT INTO employers (id, name, canonical_domain, ats_type, ats_token, first_seen, poll_status) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (emp_id, name, domain, ats_type, ats_token, now, "unpolled")
                    )
                    added += 1
        return added

    def register_from_url(self, employer_name: str, url: str) -> Optional[str]:
        detection = detect_ats(url)
        if not detection:
            return None
        adapter, ref = detection
        now = datetime.now(timezone.utc).isoformat()
        emp_id = hashlib.sha256(f"{employer_name}|{ref.token}".encode("utf-8")).hexdigest()[:16]
        with self.store._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO employers (id, name, canonical_domain, ats_type, ats_token, first_seen, poll_status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (emp_id, employer_name, ref.token, ref.ats_type, ref.token, now, "unpolled")
            )
        return emp_id

    def list_employers(self) -> List[Dict[str, Any]]:
        with self.store._connect() as conn:
            cursor = conn.execute("SELECT * FROM employers ORDER BY name")
            return [dict(row) for row in cursor.fetchall()]

    def poll_employer_feed(self, employer_id: str, client: Any = None, now_iso: Optional[str] = None) -> Dict[str, Any]:
        """Poll employer postings via ATS adapter. ZERO LLM calls."""
        now = now_iso or datetime.now(timezone.utc).isoformat()
        with self.store._connect() as conn:
            row = conn.execute("SELECT * FROM employers WHERE id = ?", (employer_id,)).fetchone()
            if not row:
                raise ValueError(f"Employer {employer_id} not found")
            emp = dict(row)

        ats_type = emp.get("ats_type")
        ats_token = emp.get("ats_token")
        if not ats_type or not ats_token:
            return {"added": 0, "unchanged": 0, "status": "no_ats_configured"}

        adapters = [a for a in get_enabled_adapters() if a.ats_type == ats_type]
        if not adapters:
            return {"added": 0, "unchanged": 0, "status": f"adapter_{ats_type}_disabled"}

        adapter = adapters[0]
        from app.services.ats.base import AtsRef
        ref = AtsRef(ats_type=ats_type, token=ats_token)
        postings = adapter.list_postings(ref, client=client)

        added = 0
        unchanged = 0

        with self.store._connect() as conn:
            for job in postings:
                title = job.get("title")
                loc = job.get("location")
                apply_url = job.get("apply_url")
                raw_str = json.dumps(job.get("raw", {}), sort_keys=True)
                content_hash = hashlib.sha256(raw_str.encode("utf-8")).hexdigest()
                identity_key = compute_identity_key(emp["name"], title, loc, apply_url)

                existing = conn.execute(
                    "SELECT id FROM posting_snapshots WHERE identity_key = ? AND content_hash = ?",
                    (identity_key, content_hash)
                ).fetchone()

                if existing:
                    unchanged += 1
                else:
                    snap_id = str(uuid.uuid4())
                    conn.execute(
                        "INSERT INTO posting_snapshots (id, identity_key, source_type, url, content_hash, fetched_at, http_status, raw_ref) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (snap_id, identity_key, f"ats_{ats_type}", apply_url or "", content_hash, now, 200, raw_str)
                    )
                    added += 1

            conn.execute(
                "UPDATE employers SET last_polled = ?, poll_status = 'polled' WHERE id = ?",
                (now, employer_id)
            )

        return {"added": added, "unchanged": unchanged, "status": "success", "count": len(postings)}


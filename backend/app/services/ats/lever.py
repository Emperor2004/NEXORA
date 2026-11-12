"""Lever ATS Adapter.

UNVERIFIED against live endpoints. Fixture-tested against official Lever Postings API specs.
"""

import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from app.services.ats.base import AtsAdapter, AtsRef


class LeverAdapter(AtsAdapter):
    ats_type = "lever"

    _URL_PATTERN = re.compile(
        r"jobs\.lever\.co/([^/?#]+)(?:/([a-f0-9\-]+))?",
        re.I
    )

    def detect(self, url: str) -> Optional[AtsRef]:
        parsed = urlsplit(url)
        match = self._URL_PATTERN.search(parsed.netloc + parsed.path)
        if match:
            token = match.group(1)
            posting_id = match.group(2)
            return AtsRef(ats_type=self.ats_type, token=token, posting_id=posting_id, base_url=url)
        return None

    def list_postings(self, ref: AtsRef, client: Any = None) -> List[Dict[str, Any]]:
        # UNVERIFIED against live Lever API endpoint
        if client:
            resp = client.get(f"https://api.lever.co/v0/postings/{ref.token}")
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list):
                    return [self.parse_posting(item) for item in data]
        return []

    def get_posting(self, ref: AtsRef, posting_id: str, client: Any = None) -> Optional[Dict[str, Any]]:
        # UNVERIFIED against live Lever API endpoint
        if client:
            resp = client.get(f"https://api.lever.co/v0/postings/{ref.token}/{posting_id}")
            if resp.status_code == 200:
                return self.parse_posting(resp.json())
        return None

    def parse_posting(self, job: Dict[str, Any]) -> Dict[str, Any]:
        title = job.get("text")
        posting_id = str(job.get("id") or "")
        categories = job.get("categories") or {}
        location = categories.get("location") if isinstance(categories, dict) else None
        commitment = categories.get("commitment") if isinstance(categories, dict) else None
        apply_url = job.get("hostedUrl") or job.get("applyUrl")
        created_at = job.get("createdAt")

        return {
            "source_type": "ats_lever",
            "posting_id": posting_id,
            "title": title,
            "location": location,
            "commitment": commitment,
            "apply_url": apply_url,
            "created_at": created_at,
            "raw": job,
        }


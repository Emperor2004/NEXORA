"""Greenhouse ATS Adapter.

UNVERIFIED against live endpoints. Fixture-tested against official Greenhouse Harvest API specs.
"""

import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from app.services.ats.base import AtsAdapter, AtsRef


class GreenhouseAdapter(AtsAdapter):
    ats_type = "greenhouse"

    _URL_PATTERN = re.compile(
        r"(?:boards|api)\.greenhouse\.io/(?:v1/boards/)?([^/?#]+)(?:/jobs/(\d+))?",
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
        # UNVERIFIED against live Greenhouse API endpoint
        if client:
            resp = client.get(f"https://boards-api.greenhouse.io/v1/boards/{ref.token}/jobs")
            if resp.status_code == 200:
                data = resp.json()
                return self.parse_feed(data)
        return []

    def get_posting(self, ref: AtsRef, posting_id: str, client: Any = None) -> Optional[Dict[str, Any]]:
        # UNVERIFIED against live Greenhouse API endpoint
        if client:
            resp = client.get(f"https://boards-api.greenhouse.io/v1/boards/{ref.token}/jobs/{posting_id}")
            if resp.status_code == 200:
                return self.parse_posting(resp.json())
        return None

    def parse_feed(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        jobs = data.get("jobs", [])
        return [self.parse_posting(job) for job in jobs]

    def parse_posting(self, job: Dict[str, Any]) -> Dict[str, Any]:
        title = job.get("title")
        posting_id = str(job.get("id") or "")
        location_obj = job.get("location") or {}
        location = location_obj.get("name") if isinstance(location_obj, dict) else str(location_obj)
        apply_url = job.get("absolute_url")
        updated_at = job.get("updated_at")

        return {
            "source_type": "ats_greenhouse",
            "posting_id": posting_id,
            "title": title,
            "location": location,
            "apply_url": apply_url,
            "updated_at": updated_at,
            "raw": job,
        }


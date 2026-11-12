"""Workable ATS Adapter.

UNVERIFIED against live endpoints. Fixture-tested against Workable public job board specs.
"""

import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from app.services.ats.base import AtsAdapter, AtsRef


class WorkableAdapter(AtsAdapter):
    ats_type = "workable"

    _URL_PATTERN = re.compile(
        r"(?:apply\.)?workable\.com/([^/?#]+)(?:/j/([a-zA-Z0-9]+))?",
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
        # UNVERIFIED against live Workable endpoint
        if client:
            resp = client.get(f"https://apply.workable.com/api/v3/accounts/{ref.token}/jobs")
            if resp.status_code == 200:
                data = resp.json()
                results = data.get("results", [])
                return [self.parse_posting(j) for j in results]
        return []

    def get_posting(self, ref: AtsRef, posting_id: str, client: Any = None) -> Optional[Dict[str, Any]]:
        # UNVERIFIED against live Workable endpoint
        return None

    def parse_posting(self, job: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "source_type": "ats_workable",
            "posting_id": str(job.get("shortcode") or job.get("id") or ""),
            "title": job.get("title"),
            "location": job.get("location"),
            "apply_url": job.get("url"),
            "published_on": job.get("published_on"),
            "raw": job,
        }


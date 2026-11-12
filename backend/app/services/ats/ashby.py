"""Ashby ATS Adapter.

UNVERIFIED against live endpoints. Fixture-tested against official Ashby Job Board API specs.
"""

import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from app.services.ats.base import AtsAdapter, AtsRef


class AshbyAdapter(AtsAdapter):
    ats_type = "ashby"

    _URL_PATTERN = re.compile(
        r"(?:jobs\.)?ashbyhq\.com/([^/?#]+)(?:/posting/([^/?#]+)|/([a-f0-9\-]+))?",
        re.I
    )

    def detect(self, url: str) -> Optional[AtsRef]:
        parsed = urlsplit(url)
        match = self._URL_PATTERN.search(parsed.netloc + parsed.path)
        if match:
            token = match.group(1)
            posting_id = match.group(2) or match.group(3)
            return AtsRef(ats_type=self.ats_type, token=token, posting_id=posting_id, base_url=url)
        return None

    def list_postings(self, ref: AtsRef, client: Any = None) -> List[Dict[str, Any]]:
        # UNVERIFIED against live Ashby endpoint
        if client:
            resp = client.post("https://api.ashbyhq.com/posting-api/job-board", json={"jobBoardName": ref.token})
            if resp.status_code == 200:
                data = resp.json()
                jobs = data.get("jobs", [])
                return [self.parse_posting(j) for j in jobs]
        return []

    def get_posting(self, ref: AtsRef, posting_id: str, client: Any = None) -> Optional[Dict[str, Any]]:
        # UNVERIFIED against live Ashby endpoint
        return None

    def parse_posting(self, job: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "source_type": "ats_ashby",
            "posting_id": str(job.get("id") or ""),
            "title": job.get("title"),
            "location": job.get("location"),
            "apply_url": job.get("jobUrl"),
            "published_at": job.get("publishedAt"),
            "raw": job,
        }


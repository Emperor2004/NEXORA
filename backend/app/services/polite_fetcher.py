"""Polite HTTP Fetcher respecting robots.txt, rate limits, conditional requests, and size bounds."""

import hashlib
import logging
import time
import urllib.robotparser
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

logger = logging.getLogger("nexora.polite_fetcher")

USER_AGENT = "NEXORA-PoliteFetcher/1.0 (internship research assistant; +https://github.com/nexora)"
MAX_RESPONSE_BYTES = 5 * 1024 * 1024  # 5 MiB


class PoliteFetcher:
    """Polite HTTP fetching with caching, rate limits, and robots.txt checking."""

    def __init__(self, inter_request_delay: float = 1.0, user_agent: str = USER_AGENT):
        self.inter_request_delay = inter_request_delay
        self.user_agent = user_agent
        self._last_request_time: Dict[str, float] = {}
        self._robot_parsers: Dict[str, urllib.robotparser.RobotFileParser] = {}

    def _host_key(self, url: str) -> str:
        parsed = urlsplit(url)
        return (parsed.hostname or "").lower()

    def is_allowed_by_robots(self, url: str, robots_txt_content: Optional[str] = None) -> bool:
        host = self._host_key(url)
        if not host:
            return False
        if host not in self._robot_parsers:
            rp = urllib.robotparser.RobotFileParser()
            if robots_txt_content is not None:
                rp.parse(robots_txt_content.splitlines())
            else:
                # Default open when no robots.txt provided in test/offline environment
                rp.allow_all = True
            self._robot_parsers[host] = rp
        return self._robot_parsers[host].can_fetch(self.user_agent, url)

    def set_robots_txt(self, host: str, content: str):
        rp = urllib.robotparser.RobotFileParser()
        rp.parse(content.splitlines())
        self._robot_parsers[host.lower()] = rp

    def wait_for_rate_limit(self, url: str, clock=time.time, sleeper=time.sleep):
        host = self._host_key(url)
        now = clock()
        last = self._last_request_time.get(host, 0.0)
        elapsed = now - last
        if elapsed < self.inter_request_delay:
            sleeper(self.inter_request_delay - elapsed)
        self._last_request_time[host] = clock()

    def build_headers(self, etag: Optional[str] = None, last_modified: Optional[str] = None) -> Dict[str, str]:
        headers = {"User-Agent": self.user_agent}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        return headers

    def validate_content_size(self, size: int) -> bool:
        return size <= MAX_RESPONSE_BYTES


"""Polite HTTP Fetcher respecting robots.txt, rate limits, conditional requests, and size bounds."""

import hashlib
import ipaddress
import logging
import socket
import time
import urllib.robotparser
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

logger = logging.getLogger("nexora.polite_fetcher")

USER_AGENT = "NEXORA-PoliteFetcher/1.0 (internship research assistant; +https://github.com/nexora)"
MAX_RESPONSE_BYTES = 5 * 1024 * 1024  # 5 MiB


def resolve_and_validate_ip(hostname: str, resolver_fn: Any = None) -> str:
    """Resolve hostname and guarantee every resolved address is global/public."""
    if not hostname:
        raise ValueError("Empty hostname cannot be resolved")
    if hostname.lower() in {"localhost"} or hostname.lower().endswith(".localhost"):
        raise ValueError("Localhost destinations are forbidden")

    try:
        if resolver_fn is not None:
            addrinfo = resolver_fn(hostname)
        else:
            addrinfo = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
    except Exception as exc:
        raise ValueError(f"DNS resolution failure for host {hostname}") from exc

    resolved_ips = []
    for item in addrinfo:
        ip = ipaddress.ip_address(item[4][0])
        if not ip.is_global or ip.is_private or ip.is_loopback or ip.is_link_local:
            raise ValueError(f"Destination IP {ip} is non-global or private; access forbidden")
        resolved_ips.append(str(ip))

    if not resolved_ips:
        raise ValueError(f"No valid public IP resolved for {hostname}")
    return resolved_ips[0]


class PoliteFetcher:
    """Polite HTTP fetching with caching, rate limits, robots.txt checking, and pinned IP resolution."""

    def __init__(self, inter_request_delay: float = 1.0, user_agent: str = USER_AGENT):
        self.inter_request_delay = inter_request_delay
        self.user_agent = user_agent
        self._last_request_time: Dict[str, float] = {}
        self._robot_parsers: Dict[str, urllib.robotparser.RobotFileParser] = {}

    def fetch_with_pinned_ip(self, url: str, resolver_fn: Any = None) -> Dict[str, Any]:
        """Validates host against SSRF/rebinding, pins resolved public IP, and returns fetch meta."""
        parsed = urlsplit(url)
        if parsed.scheme != "https":
            raise ValueError("Only credential-free HTTPS URLs are accepted")
        if parsed.username or parsed.password:
            raise ValueError("Credentials inside URLs are forbidden")

        hostname = (parsed.hostname or "").lower()
        pinned_ip = resolve_and_validate_ip(hostname, resolver_fn=resolver_fn)

        return {
            "url": url,
            "hostname": hostname,
            "pinned_ip": pinned_ip,
            "verified_public": True,
        }

    def fetch_hardened(
        self,
        url: str,
        pinned_ip: Optional[str] = None,
        transport: Any = None,
        wall_clock_timeout: float = 30.0,
    ) -> Dict[str, Any]:
        """Pin fetch connections to the validated IP (sni_hostname extension + Host header, trust_env=False).

        Asserts peer address is global and enforces 30s wall-clock deadline.
        NOTE: Marked UNVERIFIED for live network until verified with live global hosts.
        MockTransport verified for rebinding defense.
        """
        import httpx

        parsed = urlsplit(url)
        if parsed.scheme != "https":
            raise ValueError("Only HTTPS URLs are supported")
        if parsed.username or parsed.password:
            raise ValueError("Embedded credentials in URL are forbidden")

        hostname = (parsed.hostname or "").lower()
        if not hostname or hostname == "localhost" or hostname.endswith(".localhost"):
            raise ValueError("Invalid or localhost destination forbidden")

        target_ip = pinned_ip or resolve_and_validate_ip(hostname)
        peer = ipaddress.ip_address(target_ip)
        if not peer.is_global or peer.is_private or peer.is_loopback or peer.is_link_local:
            raise ValueError(f"Destination IP {target_ip} is non-global or private; access forbidden")

        port = f":{parsed.port}" if parsed.port else ""
        path = parsed.path or "/"
        query = f"?{parsed.query}" if parsed.query else ""
        pinned_url = f"{parsed.scheme}://{target_ip}{port}{path}{query}"

        headers = {
            "Host": hostname,
            "User-Agent": self.user_agent,
        }
        extensions = {
            "sni_hostname": hostname,
        }

        if wall_clock_timeout <= 0:
            raise ValueError("wall_clock_timeout must be positive")
        timeout = httpx.Timeout(
            wall_clock_timeout,
            connect=min(10.0, wall_clock_timeout),
            read=wall_clock_timeout,
            write=wall_clock_timeout,
            pool=wall_clock_timeout,
        )
        client_kwargs: Dict[str, Any] = {
            "trust_env": False,
            "timeout": timeout,
        }
        if transport is not None:
            client_kwargs["transport"] = transport

        started = time.monotonic()
        content = bytearray()
        with httpx.Client(**client_kwargs) as client:
            req = client.build_request("GET", pinned_url, headers=headers, extensions=extensions)
            response = client.send(req, stream=True)
            try:
                declared_size = response.headers.get("content-length")
                if declared_size is not None and int(declared_size) > MAX_RESPONSE_BYTES:
                    raise ValueError(f"Response exceeds {MAX_RESPONSE_BYTES} byte limit")
                for chunk in response.iter_bytes():
                    if time.monotonic() - started > wall_clock_timeout:
                        raise TimeoutError("Fetch exceeded wall-clock deadline")
                    content.extend(chunk)
                    if len(content) > MAX_RESPONSE_BYTES:
                        raise ValueError(f"Response exceeds {MAX_RESPONSE_BYTES} byte limit")
                status_code = response.status_code
            finally:
                response.close()

        return {
            "url": url,
            "pinned_ip": target_ip,
            "status_code": status_code,
            "content": bytes(content),
            "verified_global": True,
        }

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


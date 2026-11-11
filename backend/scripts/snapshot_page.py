"""Opt-in public snapshot capture. Live site behavior/permissions are UNVERIFIED."""

import argparse
import hashlib
import ipaddress
import json
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT_DIR = ROOT / "models" / "evaluations" / "gold" / "snapshots"
MAX_BYTES = 8 * 1024 * 1024
TRACKING_KEYS = {"fbclid", "gclid", "dclid", "msclkid"}


def validate_public_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Only credential-free HTTPS URLs are accepted.")
    try:
        addresses = {ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(
            parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM
        )}
    except OSError as error:
        raise ValueError("Host could not be resolved.") from error
    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("Private, loopback, and non-public destinations are not accepted.")
    return parsed


def sanitized_url(parsed):
    query = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
             if key.casefold() not in TRACKING_KEYS and not key.casefold().startswith("utm_")]
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), ""))


class PublicOnlyRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        validate_public_url(new_url)
        return super().redirect_request(request, response, code, message, headers, new_url)


def capture(url, case_id, *, allow_network=False, permission_reviewed=False, output_dir=SNAPSHOT_DIR):
    if not allow_network:
        raise PermissionError("Live capture requires the explicit --allow-network option.")
    if not permission_reviewed:
        raise PermissionError("Review source terms and robots.txt, then pass --source-permission-reviewed.")
    parsed = validate_public_url(url)
    request = Request(url, headers={"User-Agent": "NEXORA-Evaluation-Snapshot/1.0 (manual research tool)"})
    try:
        with build_opener(PublicOnlyRedirects).open(request, timeout=15) as response:
            final = urlsplit(response.geturl())
            validate_public_url(response.geturl())
            content_type = response.headers.get_content_type()
            if content_type not in {"text/html", "application/pdf"}:
                raise ValueError(f"Unsupported snapshot content type: {content_type}")
            content = response.read(MAX_BYTES + 1)
            if len(content) > MAX_BYTES:
                raise ValueError("Snapshot exceeds the 8 MiB safety limit.")
    except (HTTPError, URLError, TimeoutError) as error:
        raise RuntimeError(f"Snapshot fetch failed: {error.__class__.__name__}") from error
    suffix = ".pdf" if content_type == "application/pdf" else ".html"
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    snapshot_path = output_dir / f"{case_id}{suffix}"
    snapshot_path.write_bytes(content)
    return {
        "case_id": case_id,
        "source_url": sanitized_url(parsed),
        "final_url": sanitized_url(final),
        "snapshot_path": str(snapshot_path.relative_to(ROOT)).replace("\\", "/")
        if snapshot_path.is_relative_to(ROOT) else str(snapshot_path),
        "sha256": hashlib.sha256(content).hexdigest(),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "content_type": content_type,
        "bytes": len(content),
        "status": "UNVERIFIED: live-site access, terms, and snapshot completeness require human review",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("case_id")
    parser.add_argument("--allow-network", action="store_true")
    parser.add_argument("--source-permission-reviewed", action="store_true",
                        help="Confirm you reviewed source terms and robots.txt for this capture.")
    parser.add_argument("--output-dir", type=Path, default=SNAPSHOT_DIR)
    args = parser.parse_args()
    print(json.dumps(capture(args.url, args.case_id, allow_network=args.allow_network,
                             permission_reviewed=args.source_permission_reviewed,
                             output_dir=args.output_dir), indent=2))


if __name__ == "__main__":
    main()

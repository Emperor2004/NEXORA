"""Deterministic identity resolution and canonicalization across runs."""

import hashlib
import re
from typing import Dict, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "ref", "source", "gclid", "fbclid"}


def normalize_title(title: Optional[str]) -> str:
    if not title:
        return ""
    text = title.lower().strip()
    text = re.sub(r"[\(\[\{].*?[\)\]\}]", "", text)  # remove parentheticals like (Remote), (Summer 2027)
    text = re.sub(r"\b(internship|intern|trainee|fellow|fellowship)\b", "intern", text)
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    return re.sub(r"\s+", " ", text)


def normalize_employer(org: Optional[str]) -> str:
    if not org:
        return ""
    text = org.lower().strip()
    text = re.sub(r"\b(inc|corp|corporation|llc|ltd|pvt|limited|technologies|solutions|labs)\b", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    return re.sub(r"\s+", " ", text)


def normalize_location(loc: Optional[str]) -> str:
    if not loc:
        return ""
    text = loc.lower().strip()
    if "remote" in text or "telecommute" in text:
        return "remote"
    parts = [p.strip() for p in text.split(",") if p.strip()]
    city = parts[0] if parts else text
    city = re.sub(r"[^a-z0-9]+", "", city)
    return city


def canonical_apply_url(url: Optional[str]) -> str:
    if not url:
        return ""
    parsed = urlsplit(url)
    if not parsed.hostname:
        return ""
    params = [
        (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k.lower() not in TRACKING_PARAMS and not k.lower().startswith("utm_")
    ]
    host = parsed.hostname.lower().removeprefix("www.")
    path = parsed.path.rstrip("/") or "/"
    return urlunsplit((parsed.scheme.lower(), host, path, urlencode(params), ""))


def compute_identity_key(employer: Optional[str], title: Optional[str], location: Optional[str], apply_url: Optional[str]) -> str:
    """Compute cross-run deterministic identity key.

    Formula: normalized_employer | normalized_title | normalized_location | canonical_url
    """
    norm_emp = normalize_employer(employer)
    norm_ttl = normalize_title(title)
    norm_loc = normalize_location(location)
    canon_url = canonical_apply_url(apply_url)

    raw_identity = f"{norm_emp}|{norm_ttl}|{norm_loc}|{canon_url}"
    return hashlib.sha256(raw_identity.encode("utf-8")).hexdigest()


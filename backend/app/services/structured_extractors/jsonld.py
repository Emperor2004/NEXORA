"""Deterministic JSON-LD JobPosting extractor. Zero LLM calls."""

import json
import logging
import re
from typing import Any, Dict, List, Optional
from bs4 import BeautifulSoup

logger = logging.getLogger("nexora.structured_extractors.jsonld")


def _clean_str(val: Any) -> Optional[str]:
    if val is None:
        return None
    s = str(val).strip()
    return s if s else None


def _extract_text_or_name(val: Any) -> Optional[str]:
    if isinstance(val, dict):
        return _clean_str(val.get("name") or val.get("legalName"))
    elif isinstance(val, str):
        return _clean_str(val)
    return None


def _extract_location(val: Any) -> Optional[str]:
    if isinstance(val, dict):
        address = val.get("address")
        if isinstance(address, dict):
            parts = [
                address.get("addressLocality"),
                address.get("addressRegion"),
                address.get("addressCountry"),
            ]
            loc = ", ".join(p for p in parts if p and isinstance(p, str))
            if loc:
                return loc
            name = address.get("name")
            if name and isinstance(name, str):
                return name.strip()
        elif isinstance(address, str) and address.strip():
            return address.strip()
        name = val.get("name")
        if name and isinstance(name, str):
            return name.strip()
    elif isinstance(val, list):
        for item in val:
            loc = _extract_location(item)
            if loc:
                return loc
    elif isinstance(val, str) and val.strip():
        return val.strip()
    return None


def _extract_stipend(val: Any) -> Optional[str]:
    """Extract salary/stipend without defaulting currency to USD."""
    if isinstance(val, dict):
        currency = _clean_str(val.get("currency"))
        curr_prefix = f"{currency} " if currency else ""
        value_spec = val.get("value")
        if isinstance(value_spec, dict):
            val_val = value_spec.get("value")
            unit_text = value_spec.get("unitText") or ""
            min_v = value_spec.get("minValue")
            max_v = value_spec.get("maxValue")
            if min_v is not None and max_v is not None:
                return f"{curr_prefix}{min_v} - {max_v} {unit_text}".strip()
            if val_val is not None:
                return f"{curr_prefix}{val_val} {unit_text}".strip()
        elif value_spec is not None:
            unit_text = val.get("unitText") or ""
            return f"{curr_prefix}{value_spec} {unit_text}".strip()
    elif isinstance(val, str) and val.strip():
        return val.strip()
    return None


def _find_job_postings(data: Any) -> List[Dict[str, Any]]:
    postings = []
    if isinstance(data, list):
        for item in data:
            postings.extend(_find_job_postings(item))
    elif isinstance(data, dict):
        typ = data.get("@type")
        if typ == "JobPosting" or (isinstance(typ, list) and "JobPosting" in typ):
            postings.append(data)
        if "@graph" in data:
            postings.extend(_find_job_postings(data["@graph"]))
    return postings


def _make_evidence_item(val: Optional[str]) -> Optional[Dict[str, str]]:
    if val is None:
        return None
    return {
        "quote": str(val),
        "source_location": "JSON-LD JobPosting",
    }


def extract_job_posting_jsonld(html: str) -> List[Dict[str, Any]]:
    """Extract all JobPosting entities from JSON-LD script blocks in HTML."""
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    scripts = soup.find_all("script", attrs={"type": re.compile(r"application/ld\+json", re.I)})
    results = []

    for idx, script in enumerate(scripts):
        raw_text = script.string or script.get_text() or ""
        raw_text = raw_text.strip()
        if not raw_text:
            continue
        try:
            parsed = json.loads(raw_text)
        except Exception:
            try:
                repaired = re.sub(r",\s*([}\]])", r"\1", raw_text)
                parsed = json.loads(repaired)
            except Exception:
                continue

        postings = _find_job_postings(parsed)
        for posting in postings:
            title = _clean_str(posting.get("title"))
            employer = _extract_text_or_name(posting.get("hiringOrganization"))
            location = _extract_location(posting.get("jobLocation"))
            remote_type = _clean_str(posting.get("jobLocationType"))
            remote_policy = "Remote" if (remote_type and "TELECOMMUTE" in remote_type.upper()) else None

            stipend = _extract_stipend(posting.get("baseSalary"))
            date_posted = _clean_str(posting.get("datePosted"))
            deadline = _clean_str(posting.get("validThrough"))
            # Duration must NOT be derived from employmentType
            duration = None

            # Extract clean description text for LLM tier
            description_raw = posting.get("description")
            description_text = None
            if description_raw:
                try:
                    desc_soup = BeautifulSoup(str(description_raw), "html.parser")
                    raw_desc = desc_soup.get_text(separator=" ")
                    description_text = _clean_str(re.sub(r"\s+", " ", raw_desc))
                except Exception:
                    description_text = _clean_str(re.sub(r"\s+", " ", str(description_raw)))

            raw_snippet = json.dumps(posting, ensure_ascii=False)
            evidence = {
                "title": _make_evidence_item(title),
                "employer": _make_evidence_item(employer),
                "location": _make_evidence_item(location),
                "remote_policy": _make_evidence_item(remote_policy),
                "stipend": _make_evidence_item(stipend),
                "deadline": _make_evidence_item(deadline),
                "raw_snippet": raw_snippet,
            }

            results.append({
                "source_type": "json_ld",
                "title": title,
                "employer": employer,
                "location": location,
                "remote_policy": remote_policy,
                "stipend": stipend,
                "duration": duration,
                "deadline": deadline,
                "date_posted": date_posted,
                "apply_url": _clean_str(posting.get("url")),
                "description": description_text,
                "evidence": evidence,
                "raw_posting": posting,
            })

    return results

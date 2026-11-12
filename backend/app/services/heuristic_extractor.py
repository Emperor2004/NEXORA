"""Deterministic Heuristic & Pattern Extractor.

Extracts:
- Stipends (INR, USD, EUR formats with frequencies)
- Durations (months, weeks)
- Deadlines (dates with explicit boundary triggers)
- Remote policies (Remote, Hybrid, On-site)

Every extracted value returns an exact span quote for evidence validation. Zero LLM calls.
"""

import re
from typing import Any, Dict, Optional, Tuple

# Stipend Patterns
_INR_PATTERN = re.compile(
    r"(?:(?:₹|INR|Rs\.?)\s*([0-9]{1,3}(?:,[0-9]{2,3})*(?:\.[0-9]+)?(?:\s*(?:k|lakhs?|lac))?)"
    r"(?:\s*(?:-|to)\s*(?:₹|INR|Rs\.?)?\s*([0-9]{1,3}(?:,[0-9]{2,3})*(?:\.[0-9]+)?(?:\s*(?:k|lakhs?|lac))?))?"
    r"(?:\s*(?:/|\s*per\s*)(?:month|mo|pm|week|year|day|hr|hour))?)",
    re.I
)

_USD_EUR_PATTERN = re.compile(
    r"(?:(?:\$|USD|€|EUR)\s*([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]+)?(?:\s*k)?)"
    r"(?:\s*(?:-|to)\s*(?:\$|USD|€|EUR)?\s*([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]+)?(?:\s*k)?))?"
    r"(?:\s*(?:/|\s*per\s*)(?:month|mo|week|year|day|hr|hour))?)",
    re.I
)

# Duration Patterns
_DURATION_PATTERN = re.compile(
    r"\b([0-9]{1,2}(?:\s*(?:-|to)\s*[0-9]{1,2})?\s*(?:months?|weeks?|days?))\b|"
    r"\b(summer\s*202[6-9]|winter\s*202[6-9])\b",
    re.I
)

# Remote Policy Patterns
_REMOTE_PATTERN = re.compile(r"\b(remote|work from home|wfh|telecommute)\b", re.I)
_HYBRID_PATTERN = re.compile(r"\b(hybrid|flexible)\b", re.I)
_ONSITE_PATTERN = re.compile(r"\b(on-site|onsite|in-office)\b", re.I)

# Deadline Patterns
_DEADLINE_PATTERN = re.compile(
    r"(?:apply\s*(?:by|before)|deadline|last\s*date(?:\s*to\s*apply)?|closes?\s*on)\s*[:\-]?\s*"
    r"([0-9]{1,2}[/\-\.][0-9]{1,2}[/\-\.][0-9]{2,4}|[A-Za-z]+\s+[0-9]{1,2}(?:st|nd|rd|th)?,?\s+[0-9]{4}|[0-9]{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+,?\s+[0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2})",
    re.I
)


def extract_heuristics(text: str) -> Dict[str, Any]:
    """Deterministically extract vacancy fields with exact source evidence spans."""
    if not text:
        return {}
    results = {}
    evidence = {}

    # 1. Stipend
    match = _INR_PATTERN.search(text) or _USD_EUR_PATTERN.search(text)
    if match:
        stipend_span = match.group(0).strip()
        # Avoid false positives like year numbers without currency
        if any(sym in stipend_span for sym in ("₹", "INR", "Rs", "$", "USD", "€", "EUR")):
            results["stipend"] = stipend_span
            evidence["stipend"] = stipend_span

    # 2. Duration
    dur_match = _DURATION_PATTERN.search(text)
    if dur_match:
        dur_span = dur_match.group(0).strip()
        results["duration"] = dur_span
        evidence["duration"] = dur_span

    # 3. Remote Policy
    if _REMOTE_PATTERN.search(text):
        results["remote_policy"] = "Remote"
        evidence["remote_policy"] = _REMOTE_PATTERN.search(text).group(0).strip()
    elif _HYBRID_PATTERN.search(text):
        results["remote_policy"] = "Hybrid"
        evidence["remote_policy"] = _HYBRID_PATTERN.search(text).group(0).strip()
    elif _ONSITE_PATTERN.search(text):
        results["remote_policy"] = "On-site"
        evidence["remote_policy"] = _ONSITE_PATTERN.search(text).group(0).strip()

    # 4. Deadline
    dl_match = _DEADLINE_PATTERN.search(text)
    if dl_match:
        full_span = dl_match.group(0).strip()
        date_span = dl_match.group(1).strip()
        results["deadline"] = date_span
        evidence["deadline"] = full_span

    return {
        "fields": results,
        "evidence": evidence,
        "source_tier": "t2_heuristic",
    }


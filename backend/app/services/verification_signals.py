"""Pure Verification Signal Functions.

Each signal reports:
- signal_name: str
- triggered: bool
- polarity: "positive" (legitimacy cue) or "negative" (risk cue)
- evidence: Optional[str] (exact quote or domain evidence)
- confidence: float
- weight: float

Signals are review cues and never constitute an authenticity or fraud verdict.
"""

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

FREE_EMAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "hotmail.com", "outlook.com",
    "rediffmail.com", "protonmail.com", "zoho.com",
}

KNOWN_ATS_DOMAINS = {
    "greenhouse.io", "lever.co", "ashbyhq.com", "workable.com",
    "myworkdayjobs.com", "smartrecruiters.com", "icims.com",
}

_FEE_PATTERN = re.compile(
    r"\b(?:pay|send|deposit|registration|processing|security|training)\b.{0,40}\b(?:fee|money|deposit|charge|amount)\b|\b(?:₹|\$|INR)\s*[0-9]+.{0,30}\b(?:fee|deposit)\b",
    re.I
)

_OFF_PLATFORM_PATTERN = re.compile(
    r"\b(?:whatsapp|telegram)\b.{0,40}\b(?:apply|contact|send|message|call|cv|resume)\b|\b(?:apply|contact|send|message|call|cv|resume)\b.{0,40}\b(?:whatsapp|telegram)\b",
    re.I
)

_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")


def domain_match_signal(employer_domain: Optional[str], apply_url: Optional[str]) -> Dict[str, Any]:
    """Check if the apply URL belongs to the employer domain or a known ATS host."""
    if not apply_url:
        return {"signal_name": "domain_match", "triggered": False, "polarity": "negative",
                "evidence": None, "confidence": 0.5, "weight": 2.0}
    host = (urlsplit(apply_url).hostname or "").lower().removeprefix("www.")
    emp = (employer_domain or "").lower().strip()

    is_ats = any(host == ats or host.endswith("." + ats) for ats in KNOWN_ATS_DOMAINS)
    is_emp = bool(emp and (host == emp or host.endswith("." + emp)))

    if is_ats or is_emp:
        return {
            "signal_name": "domain_match",
            "triggered": True,
            "polarity": "positive",
            "evidence": f"Host '{host}' matches employer or verified ATS",
            "confidence": 0.95,
            "weight": 3.0,
        }
    return {
        "signal_name": "domain_match",
        "triggered": False,
        "polarity": "negative",
        "evidence": f"Host '{host}' does not match employer domain '{emp}'",
        "confidence": 0.85,
        "weight": 2.5,
    }


def expired_posting_signal(deadline_str: Optional[str], as_of: Optional[str] = None) -> Dict[str, Any]:
    """Check if the posting's deadline has passed."""
    if not deadline_str:
        return {"signal_name": "expired_posting", "triggered": False, "polarity": "negative", "evidence": None, "confidence": 0.0, "weight": 1.0}
    try:
        dt = datetime.fromisoformat(deadline_str.replace("Z", "+00:00"))
        now = datetime.fromisoformat(as_of) if as_of else datetime.now(timezone.utc)
        if dt < now:
            return {
                "signal_name": "expired_posting",
                "triggered": True,
                "polarity": "negative",
                "evidence": f"Deadline {deadline_str} is in the past relative to check time",
                "confidence": 0.9,
                "weight": 2.0,
            }
    except Exception:
        pass
    return {"signal_name": "expired_posting", "triggered": False, "polarity": "positive", "evidence": f"Deadline {deadline_str}", "confidence": 0.7, "weight": 1.0}


def free_email_contact_signal(text: str) -> Dict[str, Any]:
    """Check if contact emails use public free-mail domains."""
    for match in _EMAIL_PATTERN.finditer(text):
        full_email = match.group(0)
        domain = match.group(1).lower()
        if domain in FREE_EMAIL_DOMAINS:
            return {
                "signal_name": "free_email_contact",
                "triggered": True,
                "polarity": "negative",
                "evidence": f"Contact email '{full_email}' uses free mail provider '{domain}'",
                "confidence": 0.9,
                "weight": 4.0,
            }
    return {"signal_name": "free_email_contact", "triggered": False, "polarity": "positive", "evidence": None, "confidence": 0.5, "weight": 1.0}


def fee_request_signal(text: str) -> Dict[str, Any]:
    """Check for explicit payment or fee requests."""
    match = _FEE_PATTERN.search(text)
    if match:
        span = match.group(0).strip()
        return {
            "signal_name": "fee_request",
            "triggered": True,
            "polarity": "negative",
            "evidence": span,
            "confidence": 0.95,
            "weight": 5.0,
        }
    return {"signal_name": "fee_request", "triggered": False, "polarity": "positive", "evidence": None, "confidence": 0.5, "weight": 1.0}


def off_platform_push_signal(text: str) -> Dict[str, Any]:
    """Check for recruitment pushes to chat messaging applications."""
    match = _OFF_PLATFORM_PATTERN.search(text)
    if match:
        span = match.group(0).strip()
        return {
            "signal_name": "off_platform_push",
            "triggered": True,
            "polarity": "negative",
            "evidence": span,
            "confidence": 0.95,
            "weight": 4.5,
        }
    return {"signal_name": "off_platform_push", "triggered": False, "polarity": "positive", "evidence": None, "confidence": 0.5, "weight": 1.0}


def vague_employer_signal(employer: Optional[str]) -> Dict[str, Any]:
    """Flag missing or generic employer labels."""
    emp = (employer or "").strip().lower()
    vague_names = {"confidential", "hiring company", "top client", "leading startup", "stealth", "unknown"}
    if not emp or emp in vague_names:
        return {
            "signal_name": "vague_employer",
            "triggered": True,
            "polarity": "negative",
            "evidence": f"Employer identifier is vague or unspecified: '{employer}'",
            "confidence": 0.9,
            "weight": 2.5,
        }
    return {"signal_name": "vague_employer", "triggered": False, "polarity": "positive", "evidence": employer, "confidence": 0.8, "weight": 1.0}


def jsonld_visible_text_mismatch_signal(
    jsonld_data: Optional[Dict[str, Any]],
    visible_text: str,
) -> Dict[str, Any]:
    """Check for contradictions between structured JSON-LD data and the visible page text.

    If JSON-LD claims an employer or title that is contradicted or absent from visible text,
    this signal triggers with negative polarity.
    """
    if not jsonld_data or not visible_text:
        return {
            "signal_name": "jsonld_visible_text_mismatch",
            "triggered": False,
            "polarity": "positive",
            "evidence": None,
            "confidence": 0.5,
            "weight": 2.0,
        }

    norm_visible = re.sub(r"[^a-z0-9]+", " ", visible_text.casefold()).strip()

    title = jsonld_data.get("title")
    employer = jsonld_data.get("employer")

    title_norm = re.sub(r"[^a-z0-9]+", " ", str(title or "").casefold()).strip()
    emp_norm = re.sub(r"[^a-z0-9]+", " ", str(employer or "").casefold()).strip()

    emp_tokens = [t for t in emp_norm.split() if len(t) > 2]
    title_tokens = [t for t in title_norm.split() if len(t) > 2]

    emp_match = any(t in norm_visible for t in emp_tokens) if emp_tokens else True
    title_match = any(t in norm_visible for t in title_tokens) if title_tokens else True

    if not emp_match and emp_tokens:
        return {
            "signal_name": "jsonld_visible_text_mismatch",
            "triggered": True,
            "polarity": "negative",
            "evidence": f"JSON-LD employer '{employer}' does not appear in visible page text",
            "confidence": 0.9,
            "weight": 3.5,
        }

    if not title_match and title_tokens:
        return {
            "signal_name": "jsonld_visible_text_mismatch",
            "triggered": True,
            "polarity": "negative",
            "evidence": f"JSON-LD title '{title}' does not appear in visible page text",
            "confidence": 0.85,
            "weight": 3.0,
        }

    return {
        "signal_name": "jsonld_visible_text_mismatch",
        "triggered": False,
        "polarity": "positive",
        "evidence": "JSON-LD claims align with visible page text",
        "confidence": 0.8,
        "weight": 1.0,
    }



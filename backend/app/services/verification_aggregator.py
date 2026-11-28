"""Verification Aggregator.

Combines individual pure signals into a composite review_level:
- "low": Strong domain/source alignment, zero negative flags.
- "medium": Minor uncertainty (unverified third-party job board, unstated deadline).
- "high": Strong review cues (fee requests, off-platform chat, domain mismatch).

Signals, not verdicts: Never claims that a listing is authenticated or scam confirmed.
"""

from typing import Any, Dict, List, Optional
from app.services.verification_signals import (
    domain_match_signal,
    expired_posting_signal,
    fee_request_signal,
    free_email_contact_signal,
    off_platform_push_signal,
    vague_employer_signal,
    jsonld_visible_text_mismatch_signal,
)


def aggregate_verification(
    employer: Optional[str],
    canonical_domain: Optional[str],
    apply_url: Optional[str],
    text: str,
    deadline: Optional[str] = None,
    as_of: Optional[str] = None,
    jsonld_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    signals: List[Dict[str, Any]] = [
        domain_match_signal(canonical_domain, apply_url),
        expired_posting_signal(deadline, as_of=as_of),
        free_email_contact_signal(text),
        fee_request_signal(text),
        off_platform_push_signal(text),
        vague_employer_signal(employer),
    ]
    if jsonld_data:
        signals.append(jsonld_visible_text_mismatch_signal(jsonld_data, text))

    negative_points = 0.0
    positive_points = 0.0
    flags = []

    for s in signals:
        if s["polarity"] == "negative" and s["triggered"]:
            negative_points += s["weight"] * s["confidence"]
            flags.append(s["signal_name"])
        elif s["polarity"] == "positive" and s["triggered"]:
            positive_points += s["weight"] * s["confidence"]

    # Determine review level
    if negative_points >= 4.0:
        review_level = "high"
        summary = "Multiple review cues detected (e.g. fee request, messaging push, or domain mismatch). Review original posting before applying."
    elif negative_points >= 2.0 or not positive_points:
        review_level = "medium"
        summary = "Uncorroborated hosting or minor discrepancies noted. Independent verification recommended."
    else:
        review_level = "low"
        summary = "Standard domain and verified employer alignment observed. No elevated review cues."

    return {
        "review_level": review_level,
        "summary": summary,
        "negative_score": round(negative_points, 2),
        "positive_score": round(positive_points, 2),
        "triggered_flags": flags,
        "signals": signals,
        "is_verdict": False,
    }


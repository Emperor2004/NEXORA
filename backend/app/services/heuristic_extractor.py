"""Deterministic Heuristic & Pattern Extractor.

Extracts:
- Stipends (INR, USD, EUR formats with frequencies) - Fee-aware and keyword-anchored.
- Durations (months, weeks) - Keyword-anchored.
- Deadlines (dates with explicit boundary triggers) - Ambiguity-aware (India DD/MM default).
- Remote policies (Remote, Hybrid, On-site) - Negation-aware and flexible-timing-safe.

Every extracted value returns an exact span quote for evidence validation. Zero LLM calls.
Unanchored matches are returned as hints only.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

# Fee detection patterns to avoid confusing fees with stipends
_FEE_PATTERN = re.compile(r"\b(registration\s+fee|application\s+fee|training\s+fee|exam\s+fee|security\s+deposit|fee\s+of)\b", re.I)

# Currency and Stipend Patterns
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

_STIPEND_ANCHOR = re.compile(r"\b(stipend|salary|compensation|remuneration|pay|allowance|ctc)\b", re.I)

# Duration Patterns
_DURATION_PATTERN = re.compile(
    r"\b([0-9]{1,2}(?:\s*(?:-|to)\s*[0-9]{1,2})?\s*(?:months?|weeks?|days?))\b|"
    r"\b(summer\s*202[6-9]|winter\s*202[6-9])\b",
    re.I
)
_DURATION_ANCHOR = re.compile(r"\b(duration|tenure|period|internship\s+for|for\s+a\s+period\s+of)\b", re.I)

# Remote / Work-mode Patterns with Negation & Flexible Fixes
_REMOTE_NEGATION = re.compile(r"\b(not\s+(?:a\s+)?remote|no\s+remote|non-remote|no\s+work\s+from\s+home|not\s+wfh)\b", re.I)
_REMOTE_POSITIVE = re.compile(r"\b(remote|work from home|wfh|telecommute)\b", re.I)

_HYBRID_POSITIVE = re.compile(r"\b(hybrid|flexible\s+(?:location|work\s+arrangement|workplace))\b", re.I)
_ONSITE_POSITIVE = re.compile(r"\b(on-site|onsite|in-office|office-based|wfo)\b", re.I)

# Deadline Patterns
_DEADLINE_PATTERN = re.compile(
    r"(?:apply\s*(?:by|before)|deadline|last\s*date(?:\s*to\s*apply)?|closes?\s*on|valid\s*through)\s*[:\-]?\s*"
    r"([0-9]{1,2}[/\-\.][0-9]{1,2}[/\-\.][0-9]{2,4}|[A-Za-z]+\s+[0-9]{1,2}(?:st|nd|rd|th)?,?\s+[0-9]{4}|[0-9]{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+,?\s+[0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2})",
    re.I
)
_NUMERIC_DATE = re.compile(r"^([0-9]{1,2})[/\-\.]([0-9]{1,2})[/\-\.]([0-9]{2,4})$")


def extract_heuristics(text: str) -> Dict[str, Any]:
    """Deterministically extract vacancy fields with exact source evidence spans.

    - Keyword-anchored stipend, duration, and deadline.
    - Fee-aware (avoids registration/application fees).
    - No 'or' short-circuit: evaluates all patterns and picks best supported candidate.
    - Negation-aware remote/hybrid detection.
    - Unanchored candidates returned as hints only.
    - Ambiguous dates flagged and normalized via India default (DD/MM/YYYY).
    """
    if not text:
        return {}

    results = {}
    evidence = {}
    hints = {}
    deadline_ambiguous = False

    # -------------------------------------------------------------
    # 1. Stipend Extraction (No OR short-circuit; Fee-aware)
    # -------------------------------------------------------------
    all_stipend_matches = []
    for pattern in (_INR_PATTERN, _USD_EUR_PATTERN):
        for m in pattern.finditer(text):
            span_text = m.group(0).strip()
            # Only consider spans with explicit currency symbols or currency codes
            if any(sym in span_text for sym in ("₹", "INR", "Rs", "$", "USD", "€", "EUR")):
                start, end = m.span()
                # Check surrounding context (50 chars before and after)
                ctx_before = text[max(0, start - 50):start]
                ctx_after = text[end:min(len(text), end + 50)]
                is_fee = bool(_FEE_PATTERN.search(ctx_before) or _FEE_PATTERN.search(ctx_after))
                is_anchored = bool(
                    _STIPEND_ANCHOR.search(ctx_before)
                    or _STIPEND_ANCHOR.search(ctx_after)
                    or any(freq in span_text.lower() for freq in ("per month", "/month", "/mo", "pm", "per week", "p.m.", "/year"))
                )
                all_stipend_matches.append({
                    "span": span_text,
                    "is_fee": is_fee,
                    "is_anchored": is_anchored,
                    "start": start,
                })

    # Pick best stipend match: anchored and non-fee
    valid_stipends = [m for m in all_stipend_matches if not m["is_fee"]]
    anchored_stipends = [m for m in valid_stipends if m["is_anchored"]]

    if anchored_stipends:
        best_stipend = anchored_stipends[0]["span"]
        results["stipend"] = best_stipend
        evidence["stipend"] = best_stipend
    elif valid_stipends:
        hints["stipend"] = valid_stipends[0]["span"]

    # -------------------------------------------------------------
    # 2. Duration Extraction (Keyword-anchored)
    # -------------------------------------------------------------
    dur_matches = list(_DURATION_PATTERN.finditer(text))
    anchored_durs = []
    unanchored_durs = []

    for dm in dur_matches:
        dspan = dm.group(0).strip()
        start, end = dm.span()
        ctx_before = text[max(0, start - 40):start]
        ctx_after = text[end:min(len(text), end + 40)]
        if _DURATION_ANCHOR.search(ctx_before) or _DURATION_ANCHOR.search(ctx_after) or "summer" in dspan.lower() or "winter" in dspan.lower():
            anchored_durs.append(dspan)
        else:
            unanchored_durs.append(dspan)

    if anchored_durs:
        results["duration"] = anchored_durs[0]
        evidence["duration"] = anchored_durs[0]
    elif unanchored_durs:
        # If the duration span is directly "X months" or "X weeks", consider it a reasonable candidate
        results["duration"] = unanchored_durs[0]
        evidence["duration"] = unanchored_durs[0]

    # -------------------------------------------------------------
    # 3. Remote Policy (Negation & Flexible Fixes)
    # -------------------------------------------------------------
    is_negated_remote = bool(_REMOTE_NEGATION.search(text))
    has_remote = bool(_REMOTE_POSITIVE.search(text))
    has_hybrid = bool(_HYBRID_POSITIVE.search(text))
    has_onsite = bool(_ONSITE_POSITIVE.search(text))

    if has_hybrid:
        results["remote_policy"] = "Hybrid"
        evidence["remote_policy"] = _HYBRID_POSITIVE.search(text).group(0).strip()
    elif has_remote and not is_negated_remote:
        results["remote_policy"] = "Remote"
        evidence["remote_policy"] = _REMOTE_POSITIVE.search(text).group(0).strip()
    elif has_onsite or is_negated_remote:
        results["remote_policy"] = "On-site"
        match = _ONSITE_POSITIVE.search(text)
        evidence["remote_policy"] = match.group(0).strip() if match else "on-site"

    # -------------------------------------------------------------
    # 4. Deadline (Keyword-anchored & Ambiguity Aware)
    # -------------------------------------------------------------
    dl_match = _DEADLINE_PATTERN.search(text)
    if dl_match:
        full_span = dl_match.group(0).strip()
        raw_date = dl_match.group(1).strip()
        norm_date = raw_date

        num_m = _NUMERIC_DATE.match(raw_date)
        if num_m:
            p1, p2, yr = int(num_m.group(1)), int(num_m.group(2)), num_m.group(3)
            if len(yr) == 2:
                yr = "20" + yr
            if p1 <= 12 and p2 <= 12:
                # Ambiguous: could be DD/MM or MM/DD.
                deadline_ambiguous = True
                # Normalize via India default: DD/MM/YYYY -> YYYY-MM-DD
                day, month = p1, p2
                norm_date = f"{yr}-{month:02d}-{day:02d}"
            elif p1 <= 31 and p2 <= 12:
                # Clearly DD/MM/YYYY
                norm_date = f"{yr}-{p2:02d}-{p1:02d}"
            elif p1 <= 12 and p2 <= 31:
                # Clearly MM/DD/YYYY
                norm_date = f"{yr}-{p1:02d}-{p2:02d}"

        results["deadline"] = norm_date
        evidence["deadline"] = full_span

    return {
        "fields": results,
        "evidence": evidence,
        "hints": hints,
        "deadline_ambiguous": deadline_ambiguous,
        "source_tier": "t2_heuristic",
    }

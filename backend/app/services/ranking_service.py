"""Multi-Factor Opportunity Ranking Service with Explainability and Weight Configuration.

Features:
- Eligibility tri-state score
- Target relevance (domain & taxonomy matching)
- Evidence coverage (ratio of source-supported fields)
- Field completeness (core fields present)
- Stipend quality (normalized pay competitiveness)
- Deadline urgency (upcoming deadlines prioritized)
- Verification level (trust score from verification aggregator)
- Location fit (preference matching)

Every factor contribution is reported and always sums exactly to the total score.
"""

from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
import yaml

from app.services.candidate_quality_service import assess_candidate
from app.services.eligibility_service import SUPPORTED_EVIDENCE_STATUSES
from app.services.local_embeddings import compute_role_similarity

CONFIG_PATH = Path(__file__).resolve().parents[2] / "models" / "registry" / "ranking_weights.yaml"

DEFAULT_WEIGHTS = {
    "eligibility": 30.0,
    "target_relevance": 20.0,
    "evidence_coverage": 15.0,
    "field_completeness": 10.0,
    "stipend_quality": 8.0,
    "deadline_urgency": 7.0,
    "verification_level": 5.0,
    "location_fit": 5.0,
}

CORE_FIELDS = {
    "opportunity_title": 1,
    "organization": 1,
    "location": 1,
    "duration": 1,
    "stipend": 1,
    "deadline": 1,
    "application_url": 1,
}

DOMAIN_ALIASES = {
    "artificial intelligence": {"artificial_intelligence"},
    "ai": {"artificial_intelligence"},
    "machine learning": {"machine_learning"},
    "ml": {"machine_learning"},
    "computer vision": {"computer_vision"},
    "natural language processing": {"nlp"},
    "nlp": {"nlp"},
    "data science": {"data_science"},
    "robotics": {"robotics"},
    "deep learning": {"deep_learning"},
    "generative ai": {"generative_ai"},
    "research": {"research"},
}


def load_ranking_weights(config_path: Optional[Path] = None) -> Dict[str, float]:
    path = config_path or CONFIG_PATH
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
                weights = {}
                for k, v in data.items():
                    if isinstance(v, dict) and "weight" in v:
                        weights[k] = float(v["weight"])
                    elif isinstance(v, (int, float)):
                        weights[k] = float(v)
                if weights:
                    return weights
        except Exception:
            pass
    return DEFAULT_WEIGHTS.copy()


def _target_tags(target_domains):
    tags = set()
    for domain in target_domains or []:
        key = str(domain).strip().casefold()
        tags.update(DOMAIN_ALIASES.get(key, set()))
    return tags


def _parse_stipend_numeric(stipend_str: str) -> float:
    """Extract approximate monthly INR value for ranking comparison."""
    if not stipend_str:
        return 0.0
    text = str(stipend_str).replace(",", "").lower()
    # Check if k (e.g., 80k)
    k_match = re.search(r"(\d+(?:\.\d+)?)\s*k", text)
    if k_match:
        val = float(k_match.group(1)) * 1000.0
    else:
        num_match = re.search(r"(\d+(?:\.\d+)?)", text)
        val = float(num_match.group(1)) if num_match else 0.0

    # Currency conversion approximation for sorting
    if "$" in text or "usd" in text:
        val *= 85.0
    elif "€" in text or "eur" in text:
        val *= 90.0

    # Hourly adjustment to monthly (160 hrs/mo)
    if "/hr" in text or "per hour" in text or "hourly" in text:
        val *= 160.0

    return val


def compute_stipend_score(stipend_str: str, max_weight: float) -> tuple[float, str]:
    if not stipend_str:
        return 0.0, "Unstated or unpaid"
    val = _parse_stipend_numeric(stipend_str)
    if val >= 80000:
        score = max_weight
        reason = f"Highly competitive stipend ({stipend_str})"
    elif val >= 40000:
        score = max_weight * 0.75
        reason = f"Competitive stipend ({stipend_str})"
    elif val > 0:
        score = max_weight * 0.4
        reason = f"Modest stipend ({stipend_str})"
    else:
        score = 0.0
        reason = "Unstated stipend"
    return round(score, 2), reason


def compute_deadline_urgency(deadline_str: str, max_weight: float) -> tuple[float, str]:
    if not deadline_str:
        return round(max_weight * 0.4, 2), "No explicit deadline provided"
    
    # Parse date
    dl_date = None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            dl_date = datetime.strptime(deadline_str.strip()[:10], fmt)
            break
        except Exception:
            continue
    
    if not dl_date:
        return round(max_weight * 0.4, 2), f"Unparseable deadline format: {deadline_str}"

    now = datetime.now()
    days_left = (dl_date - now).days

    if days_left < 0:
        return 0.0, f"Deadline passed ({abs(days_left)} days ago)"
    elif days_left <= 7:
        return max_weight, f"Imminent deadline ({days_left} days remaining)"
    elif days_left <= 30:
        return round(max_weight * 0.8, 2), f"Upcoming deadline ({days_left} days remaining)"
    elif days_left <= 90:
        return round(max_weight * 0.5, 2), f"Distant deadline ({days_left} days remaining)"
    else:
        return round(max_weight * 0.3, 2), f"Far future deadline ({days_left} days remaining)"


def compute_verification_score(review_level: str, max_weight: float) -> tuple[float, str]:
    level = str(review_level or "medium").lower()
    if level == "low":
        return max_weight, "Verified employer domain and zero warning cues (low review)"
    elif level == "medium":
        return round(max_weight * 0.5, 2), "Unverified source or minor discrepancies (medium review)"
    else:
        return 0.0, "Multiple warning cues detected (high review required)"


def rank_opportunity(
    record: dict,
    candidate_profile: Optional[dict] = None,
    weights_override: Optional[Dict[str, float]] = None,
) -> dict:
    """Ranks an opportunity against a profile with full factor breakdown and explainability."""
    weights = weights_override or load_ranking_weights()
    extraction = record.get("extraction", record)
    assessment = record.get("eligibility", {})
    profile = candidate_profile or {}

    factors: List[Dict[str, Any]] = []

    # 1. Eligibility tri-state
    w_elig = weights.get("eligibility", 30.0)
    status = assessment.get("status", "needs_review")
    elig_score = w_elig if status == "eligible" else (w_elig * 0.5 if status == "needs_review" else 0.0)
    factors.append({
        "name": "eligibility",
        "score": round(elig_score, 2),
        "max": w_elig,
        "reason": f"Eligibility status: {status}",
    })

    # 2. Target domain & skill relevance
    w_rel = weights.get("target_relevance", 20.0)
    target_tags = _target_tags(profile.get("target_domains"))
    excerpt = " ".join([
        *(extraction.get("research_areas") or []),
        *(extraction.get("required_skills") or []),
    ])
    quality = assess_candidate({
        "opportunity_title": extraction.get("opportunity_title"),
        "organization": extraction.get("organization"),
        "source_excerpt": excerpt,
    })
    matching_tags = target_tags.intersection(quality["relevance_tags"])
    if target_tags:
        rel_score = w_rel * (len(matching_tags) / len(target_tags))
    else:
        rel_score = w_rel * 0.5 if quality["relevance_tags"] else 0.0
    factors.append({
        "name": "target_relevance",
        "score": round(rel_score, 2),
        "max": w_rel,
        "reason": f"Matched domain tags: {', '.join(sorted(matching_tags)) or 'none'}",
    })

    # 3. Evidence Coverage
    w_ev = weights.get("evidence_coverage", 15.0)
    field_validation = record.get("evidence_validation", {}).get("field_validation", {})
    supported_count = sum(
        v.get("status") in SUPPORTED_EVIDENCE_STATUSES for v in field_validation.values()
    ) if field_validation else 0
    populated_count = sum(
        v not in (None, "", [])
        for k, v in extraction.items()
        if k not in {"document_kind", "evidence", "extraction_notes"}
    )
    ev_score = (w_ev * supported_count / populated_count) if populated_count and field_validation else (w_ev * 0.8)
    factors.append({
        "name": "evidence_coverage",
        "score": round(ev_score, 2),
        "max": w_ev,
        "reason": f"{supported_count}/{populated_count} fields supported by source quote" if field_validation else "Standard extraction provenance",
    })

    # 4. Field Completeness
    w_comp = weights.get("field_completeness", 10.0)
    present_core = sum(bool(extraction.get(f)) for f in CORE_FIELDS)
    comp_score = w_comp * (present_core / len(CORE_FIELDS))
    factors.append({
        "name": "field_completeness",
        "score": round(comp_score, 2),
        "max": w_comp,
        "reason": f"{present_core}/{len(CORE_FIELDS)} core posting attributes populated",
    })

    # 5. Stipend Quality
    w_stip = weights.get("stipend_quality", 8.0)
    stip_score, stip_reason = compute_stipend_score(extraction.get("stipend"), w_stip)
    factors.append({
        "name": "stipend_quality",
        "score": stip_score,
        "max": w_stip,
        "reason": stip_reason,
    })

    # 6. Deadline Urgency
    w_urg = weights.get("deadline_urgency", 7.0)
    urg_score, urg_reason = compute_deadline_urgency(extraction.get("deadline") or extraction.get("application_deadline"), w_urg)
    factors.append({
        "name": "deadline_urgency",
        "score": urg_score,
        "max": w_urg,
        "reason": urg_reason,
    })

    # 7. Verification Level
    w_ver = weights.get("verification_level", 5.0)
    review_level = record.get("verification", {}).get("review_level", "medium")
    ver_score, ver_reason = compute_verification_score(review_level, w_ver)
    factors.append({
        "name": "verification_level",
        "score": ver_score,
        "max": w_ver,
        "reason": ver_reason,
    })

    # 8. Location Fit
    w_loc = weights.get("location_fit", 5.0)
    preferred_locations = [
        str(v).strip().casefold()
        for v in profile.get("preferred_locations", [])
        if str(v).strip()
    ]
    opportunity_location = str(extraction.get("location") or "").casefold()
    if not preferred_locations:
        loc_score = w_loc * 0.5
        loc_reason = "No location preference supplied (neutral)"
    else:
        loc_matches = any(
            pref in opportunity_location or opportunity_location in pref
            for pref in preferred_locations
            if opportunity_location
        )
        loc_score = w_loc if loc_matches else 0.0
        loc_reason = "Matches candidate preferred location" if loc_matches else "No preferred location match"
    factors.append({
        "name": "location_fit",
        "score": round(loc_score, 2),
        "max": w_loc,
        "reason": loc_reason,
    })

    total_score = round(sum(f["score"] for f in factors), 2)

    return {
        "score": total_score,
        "factors": factors,
        "relevance_tags": quality["relevance_tags"],
    }

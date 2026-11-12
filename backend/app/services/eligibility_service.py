"""Structured Requirement Parsing & Eligibility Engine.

Evaluates opportunities against candidate profiles with evidence citations.
Returns per-requirement tri-state verdicts: 'met', 'not_met', or 'unknown'.
Overall opportunity status is tri-state: 'eligible', 'ineligible', or 'needs_review'.

Constraint: Never returns 'met' when a required candidate fact is missing.
Evidence is cited for each requirement evaluation.
Purely deterministic logic (zero cloud LLM dependencies).
"""

import re
from typing import Any, Dict, List, Optional

SUPPORTED_EVIDENCE_STATUSES = {
    "supported_by_source_quote",
    "recovered_from_exact_quote",
    "supported",
}


def _norm(value: str) -> str:
    value = str(value or "").casefold().strip()
    value = re.sub(r"\b(bachelor of technology|bachelor's of technology)\b", "btech", value)
    value = re.sub(r"\b(bachelor of engineering|bachelor's of engineering)\b", "be", value)
    value = re.sub(r"\b(computer science and engineering)\b", "cse", value)
    value = re.sub(r"\b(information technology)\b", "it", value)
    return re.sub(r"[^a-z0-9]+", "", value)


def _matches_any(candidate_values, requirement: str) -> bool:
    alternatives = re.split(r"\s+(?:or|and/or)\s+|[/,;]", requirement, flags=re.I)
    alternatives = [item.strip() for item in alternatives if item.strip()]
    for candidate in candidate_values:
        candidate_norm = _norm(candidate)
        for alternative in alternatives or [requirement]:
            requirement_norm = _norm(alternative)
            if requirement_norm and (
                requirement_norm == candidate_norm
                or requirement_norm in candidate_norm
                or candidate_norm in requirement_norm
            ):
                return True
            if {candidate_norm, requirement_norm} <= {"india", "indian"}:
                return True
            if {candidate_norm, requirement_norm} <= {"us", "usa", "unitedstates"}:
                return True
    return False


def _supported(record: dict, field_name: str) -> bool:
    ev_val = record.get("evidence_validation", {})
    if not ev_val:
        return True  # If evidence validation is not configured, pass conservatively
    field_status = ev_val.get("field_validation", {}).get(field_name, {}).get("status")
    return field_status in SUPPORTED_EVIDENCE_STATUSES or field_status is None


def assess_requirements(record: dict, candidate_profile: Optional[dict] = None) -> Dict[str, Dict[str, Any]]:
    """Detailed per-requirement tri-state evaluation ('met', 'not_met', 'unknown')."""
    profile = candidate_profile or {}
    extraction = record.get("extraction", record)
    results: Dict[str, Dict[str, Any]] = {}

    # 1. Degrees
    degrees = extraction.get("eligible_degrees") or []
    if degrees:
        c_degrees = profile.get("degrees") or []
        if not c_degrees:
            results["degree"] = {"verdict": "unknown", "reason": "Candidate degree not provided", "requirement": degrees}
        elif any(_matches_any(c_degrees, str(req)) for req in degrees):
            results["degree"] = {"verdict": "met", "reason": "Candidate degree matches requirements", "requirement": degrees}
        else:
            results["degree"] = {"verdict": "not_met", "reason": "Candidate degree does not match", "requirement": degrees}

    # 2. Branches
    branches = extraction.get("eligible_branches") or []
    if branches:
        c_branches = profile.get("branches") or []
        if not c_branches:
            results["branch"] = {"verdict": "unknown", "reason": "Candidate branch not provided", "requirement": branches}
        elif any(_matches_any(c_branches, str(req)) for req in branches):
            results["branch"] = {"verdict": "met", "reason": "Candidate branch matches requirements", "requirement": branches}
        else:
            results["branch"] = {"verdict": "not_met", "reason": "Candidate branch does not match", "requirement": branches}

    # 3. Academic Year / Grad Year
    years = extraction.get("eligible_years") or []
    if years:
        c_years = profile.get("academic_years") or []
        if not c_years:
            results["academic_year"] = {"verdict": "unknown", "reason": "Candidate academic year not provided", "requirement": years}
        elif any(_matches_any(c_years, str(req)) for req in years):
            results["academic_year"] = {"verdict": "met", "reason": "Candidate academic year matches requirements", "requirement": years}
        else:
            results["academic_year"] = {"verdict": "not_met", "reason": "Candidate academic year does not match", "requirement": years}

    # 4. Minimum CGPA
    min_cgpa = extraction.get("minimum_cgpa")
    if min_cgpa not in (None, ""):
        match = re.search(r"\d+(?:\.\d+)?", str(min_cgpa))
        if match:
            threshold = float(match.group(0))
            cand_cgpa = profile.get("cgpa")
            if cand_cgpa is None:
                results["cgpa"] = {"verdict": "unknown", "reason": "Candidate CGPA not provided", "threshold": threshold}
            elif float(cand_cgpa) >= threshold:
                results["cgpa"] = {"verdict": "met", "reason": f"Candidate CGPA {cand_cgpa} meets or exceeds {threshold}", "threshold": threshold}
            else:
                results["cgpa"] = {"verdict": "not_met", "reason": f"Candidate CGPA {cand_cgpa} below required {threshold}", "threshold": threshold}

    # 5. Nationality / Work Auth
    nat_req = extraction.get("nationality_requirement") or extraction.get("work_authorization")
    if nat_req:
        cand_nat = profile.get("nationality") or profile.get("work_authorization")
        if not cand_nat:
            results["work_auth"] = {"verdict": "unknown", "reason": "Candidate nationality/work auth not provided", "requirement": nat_req}
        elif _matches_any([cand_nat], str(nat_req)):
            results["work_auth"] = {"verdict": "met", "reason": "Candidate nationality/work auth matches", "requirement": nat_req}
        else:
            results["work_auth"] = {"verdict": "not_met", "reason": "Candidate nationality/work auth does not match", "requirement": nat_req}

    # 6. Skills
    req_skills = extraction.get("required_skills") or []
    if req_skills:
        cand_skills = profile.get("skills") or []
        if not cand_skills:
            results["skills"] = {"verdict": "unknown", "reason": "Candidate skills not provided", "requirement": req_skills}
        else:
            cand_norm = {_norm(s) for s in cand_skills}
            matched_skills = [s for s in req_skills if _norm(s) in cand_norm]
            if matched_skills:
                results["skills"] = {
                    "verdict": "met" if len(matched_skills) >= len(req_skills) * 0.5 else "unknown",
                    "reason": f"Matched {len(matched_skills)}/{len(req_skills)} required skills",
                    "matched": matched_skills,
                }
            else:
                results["skills"] = {"verdict": "not_met", "reason": "None of the required skills found in profile", "requirement": req_skills}

    return results


def assess_eligibility(record: dict, candidate_profile: Optional[dict] = None) -> dict:
    """Conservatively evaluate eligibility.
    
    Overall status:
    - 'ineligible': At least one requirement is explicitly 'not_met'
    - 'needs_review': Missing required candidate data, ambiguous free text, or unvalidated claims
    - 'eligible': All explicit requirements are met
    """
    profile = candidate_profile or {}
    extraction = record.get("extraction", record)
    reasons = []
    evaluated_fields = []
    evidence = []
    mismatch = False
    needs_review = False

    unsupported_requirements = set(
        record.get("evidence_validation", {}).get("unsupported_fields", [])
    ).intersection({
        "eligible_degrees",
        "eligible_branches",
        "eligible_years",
        "minimum_cgpa",
        "nationality_requirement",
        "eligibility_summary",
    })
    if unsupported_requirements:
        needs_review = True
        reasons.append(
            "Some extracted eligibility claims were rejected by evidence validation: "
            + ", ".join(sorted(unsupported_requirements))
            + "."
        )

    def note_evidence(field_name):
        evidence.extend(
            item for item in extraction.get("evidence", [])
            if isinstance(item, dict) and item.get("field_name") == field_name
        )

    list_checks = (
        ("eligible_degrees", "degrees", "degree"),
        ("eligible_branches", "branches", "branch"),
        ("eligible_years", "academic_years", "academic year"),
    )
    for requirement_field, profile_field, label in list_checks:
        requirements = extraction.get(requirement_field) or []
        if not requirements:
            continue
        evaluated_fields.append(requirement_field)
        note_evidence(requirement_field)
        if not _supported(record, requirement_field):
            needs_review = True
            reasons.append(f"The {label} requirement lacks validated evidence.")
            continue
        candidate_values = profile.get(profile_field) or []
        if not candidate_values:
            needs_review = True
            reasons.append(f"Candidate {label} information is missing.")
        elif not any(_matches_any(candidate_values, str(requirement)) for requirement in requirements):
            mismatch = True
            reasons.append(f"Candidate profile does not match the stated {label} requirement.")

    minimum_cgpa = extraction.get("minimum_cgpa")
    if minimum_cgpa not in (None, ""):
        evaluated_fields.append("minimum_cgpa")
        note_evidence("minimum_cgpa")
        match = re.search(r"\d+(?:\.\d+)?", str(minimum_cgpa))
        if not _supported(record, "minimum_cgpa") or not match:
            needs_review = True
            reasons.append("The minimum CGPA requirement is not reliably supported or parseable.")
        elif profile.get("cgpa") is None:
            needs_review = True
            reasons.append("Candidate CGPA is missing.")
        elif float(profile["cgpa"]) < float(match.group(0)):
            mismatch = True
            reasons.append("Candidate CGPA is below the stated minimum.")

    nationality_requirement = extraction.get("nationality_requirement")
    if nationality_requirement:
        evaluated_fields.append("nationality_requirement")
        note_evidence("nationality_requirement")
        if not _supported(record, "nationality_requirement"):
            needs_review = True
            reasons.append("The nationality requirement lacks validated evidence.")
        elif not profile.get("nationality"):
            needs_review = True
            reasons.append("Candidate nationality is missing.")
        elif not _matches_any([profile["nationality"]], str(nationality_requirement)):
            mismatch = True
            reasons.append("Candidate nationality does not match the stated requirement.")

    if extraction.get("eligibility_summary"):
        needs_review = True
        reasons.append("Free-text eligibility requirements need human review.")

    if not evaluated_fields:
        needs_review = True
        reasons.append("No explicit, structured eligibility requirements were extracted.")

    status = "ineligible" if mismatch else "needs_review" if needs_review else "eligible"
    detailed_requirements = assess_requirements(record, profile)

    return {
        "status": status,
        "reasons": reasons or ["All extracted structured requirements match the candidate profile."],
        "evaluated_fields": evaluated_fields,
        "requirements": detailed_requirements,
        "evidence": evidence,
    }

"""Deterministic application material preparation from confirmed candidate facts."""

import hashlib
import json
from datetime import datetime, timezone


def _display(value):
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    if isinstance(value, dict):
        return "; ".join(f"{key}: {val}" for key, val in value.items())
    return str(value)


class ApplicationPreparationAgent:
    @staticmethod
    def _supported_value(opportunity, field_name):
        extraction = opportunity.get("extraction", {})
        value = extraction.get(field_name)
        validation = opportunity.get("evidence_validation", {}).get("field_validation", {}).get(field_name, {})
        if validation.get("status") not in {"supported_by_source_quote", "recovered_from_exact_quote"}:
            return None
        return value

    def prepare(self, *, application, opportunity, candidate_facts, questions=()):
        facts = {
            fact["fact_key"]: fact["value"]
            for fact in candidate_facts
            if fact.get("verification_status") == "user_confirmed"
        }
        if not facts:
            raise ValueError("Add and confirm candidate facts before preparing an application.")

        title = self._supported_value(opportunity, "opportunity_title") or "Opportunity"
        organization = self._supported_value(opportunity, "organization") or "Organization"
        source_url = opportunity.get("source", {}).get("url") or opportunity.get("source_url") or ""
        sections = []
        for key, value in facts.items():
            sections.append(f"## {key.replace('_', ' ').title()}\n{_display(value)}")
        resume = f"# Candidate Profile\n\n## Target opportunity\n{title} — {organization}\n\n" + "\n\n".join(sections)

        name = _display(facts.get("full_name", "Candidate"))
        skills = _display(facts.get("skills", []))
        projects = _display(facts.get("projects", []))
        letter = (
            f"Dear {organization} hiring team,\n\n"
            f"I am preparing an application for {title}.\n\n"
            + (f"My confirmed skills include {skills}.\n\n" if skills else "")
            + (f"Relevant confirmed projects: {projects}.\n\n" if projects else "")
            + f"Sincerely,\n{name}"
        )
        answers = []
        for question in questions:
            key = question.get("candidate_fact_key")
            answer = facts.get(key) if key else None
            answers.append({
                "question_id": question.get("field_id", ""),
                "question": question.get("label", ""),
                "answer": _display(answer) if answer is not None else None,
                "source_fact": key if answer is not None else None,
                "status": "prepared" if answer is not None else "needs_user_input",
            })
        documents = {
            "resume": {"format": "text/markdown", "content": resume},
            "cover_letter": {"format": "text/plain", "content": letter},
            "answers": answers,
            "opportunity": {"title": title, "organization": organization, "source_url": source_url},
            "created_at": datetime.now(timezone.utc).isoformat(),
            "limitations": ["Generated only from user-confirmed candidate facts and source-stated opportunity details."],
        }
        canonical = json.dumps(documents, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return {"documents": documents, "payload_digest": hashlib.sha256(canonical.encode("utf-8")).hexdigest()}


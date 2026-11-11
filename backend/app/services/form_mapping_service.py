"""Conservative deterministic matching from form fields to confirmed candidate facts."""


class FormMappingService:
    def map_fields(self, fields, candidate_facts):
        facts = {
            fact["fact_key"]: fact["value"] for fact in candidate_facts
            if fact.get("verification_status") == "user_confirmed"
        }
        mappings = []
        for field in fields:
            field_id = field["field_id"]
            label = field["label"].casefold().replace(" ", "_")
            legal = field.get("legal_declaration", False)
            candidates = [key for key in facts if key == label or key.replace("_", " ") == field["label"].casefold()]
            key = candidates[0] if len(candidates) == 1 and not legal else None
            mappings.append({
                "field_id": field_id,
                "candidate_fact_key": key,
                "value": facts.get(key) if key else None,
                "confidence": "exact" if key else "unmapped",
                "requires_user_input": legal or field.get("required", False) and not key,
                "legal_declaration": legal,
                "required": field.get("required", False),
            })
        return mappings


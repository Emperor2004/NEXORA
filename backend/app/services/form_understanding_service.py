"""Normalize portal-provided form fields; does not inspect or bypass protected pages."""

from app.schemas.application import FormField


class FormUnderstandingService:
    def understand(self, fields):
        normalized = []
        for field in fields:
            item = FormField.model_validate(field)
            label = item.label.casefold()
            item.legal_declaration = item.legal_declaration or any(
                phrase.casefold() in label
                for phrase in (
                    "i agree", "agree to", "certify", "declare", "consent",
                    "authorize", "acknowledge", "terms and conditions",
                    "privacy policy", "accurate and complete",
                )
            )
            normalized.append(item.model_dump())
        return normalized


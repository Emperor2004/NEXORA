from typing import Any, TypedDict


class ApplicationPreparationState(TypedDict, total=False):
    application_id: str
    application_questions: list[dict[str, Any]]
    preparation: dict[str, Any]
    status: str
    error_category: str


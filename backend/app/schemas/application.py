import json
import ipaddress
from typing import Any, Literal
from urllib.parse import parse_qsl, urlsplit

from pydantic import BaseModel, Field, HttpUrl, field_validator


def validate_application_url(value):
    parsed = urlsplit(str(value))
    hostname = parsed.hostname or ""
    try:
        local = ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        local = hostname.casefold() == "localhost"
    if parsed.scheme.casefold() != "https" and not local:
        raise ValueError("Application portal URLs must use HTTPS.")
    if parsed.username or parsed.password:
        raise ValueError("Credentials must not be embedded in an application URL.")
    sensitive_keys = {"token", "access_token", "api_key", "apikey", "password", "session"}
    if any(key.casefold() in sensitive_keys for key, _ in parse_qsl(parsed.query)):
        raise ValueError("Secret query parameters are not permitted in an application URL.")
    return value


ApplicationLifecycleStatus = Literal[
    "prepared", "awaiting_approval", "approved", "submitted",
    "submission_failed", "confirmation_unavailable",
]


class CandidateFactInput(BaseModel):
    fact_key: str = Field(min_length=2, max_length=80, pattern=r"^[a-z][a-z0-9_.-]*$")
    value: Any
    verified: bool = False
    source_label: str = Field(default="", max_length=200)
    evidence_quote: str = Field(default="", max_length=1000)

    @field_validator("fact_key")
    @classmethod
    def reject_credential_fields(cls, value):
        forbidden = ("password", "credential", "secret", "token", "cookie", "private_key")
        if any(item in value.casefold() for item in forbidden):
            raise ValueError("Credential values must not be stored as candidate facts.")
        return value

    @field_validator("value")
    @classmethod
    def limit_value_size(cls, value):
        try:
            encoded = json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError) as error:
            raise ValueError("Candidate fact values must be JSON-serializable.") from error
        if len(encoded) > 12_000:
            raise ValueError("Candidate fact values must be 12,000 characters or fewer.")
        return value


class CandidateFactsUpdate(BaseModel):
    facts: list[CandidateFactInput] = Field(min_length=1, max_length=100)


class PreparationRequest(BaseModel):
    application_id: str = Field(min_length=1, max_length=100)
    application_questions: list[dict[str, Any]] = Field(default_factory=list, max_length=50)


class ApprovalRequest(BaseModel):
    preparation_id: str = Field(min_length=1, max_length=100)
    payload_digest: str = Field(min_length=64, max_length=64)
    explicit_confirmation: bool


class SubmissionRequest(BaseModel):
    preparation_id: str = Field(min_length=1, max_length=100)
    adapter_name: str = Field(min_length=1, max_length=80)
    application_url: HttpUrl
    final_confirmation: bool

    _safe_url = field_validator("application_url")(validate_application_url)


class FormPreviewRequest(BaseModel):
    adapter_name: str = Field(min_length=1, max_length=80)
    application_url: HttpUrl

    _safe_url = field_validator("application_url")(validate_application_url)


class FormField(BaseModel):
    field_id: str = Field(min_length=1, max_length=120)
    label: str = Field(min_length=1, max_length=500)
    field_type: str = Field(default="text", max_length=40)
    required: bool = False
    legal_declaration: bool = False


class FormMapping(BaseModel):
    field_id: str
    candidate_fact_key: str | None = None
    value: Any = None
    confidence: Literal["exact", "review", "unmapped"]
    requires_user_input: bool = False


class SubmissionEvidence(BaseModel):
    confirmation_reference: str | None = Field(default=None, max_length=500)
    confirmation_text: str | None = Field(default=None, max_length=2000)
    observed_at: str
    application_url: str
    evidence_type: Literal["official_api_response", "portal_confirmation", "manual_confirmation"]


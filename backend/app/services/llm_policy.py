"""LLM Data Classification and Provider Policy Enforcement.

Governs routing boundaries between data classes and LLM providers.
"""

import os
from typing import Optional

VALID_DATA_CLASSES = {"PUBLIC_VACANCY", "USER_BRIEF", "CANDIDATE_PROFILE"}

PRIVACY_TO_DATA_CLASS = {
    "public": "PUBLIC_VACANCY",
    "public_source_content": "PUBLIC_VACANCY",
    "user_provided": "USER_BRIEF",
    "candidate_profile": "CANDIDATE_PROFILE",
    "sensitive": "CANDIDATE_PROFILE",
}


def canonical_data_class(
    data_class: Optional[str] = None,
    privacy_classification: Optional[str] = None,
) -> str:
    """Validate and canonicalize data_class. Fails closed on missing or invalid class."""
    if data_class is not None:
        norm = str(data_class).strip().upper()
        if not norm or norm not in VALID_DATA_CLASSES:
            raise ValueError(
                f"Invalid or empty data_class: '{data_class}'. Must be one of {sorted(VALID_DATA_CLASSES)}"
            )
        return norm

    if privacy_classification is not None:
        norm_priv = str(privacy_classification).strip().lower()
        if norm_priv in PRIVACY_TO_DATA_CLASS:
            return PRIVACY_TO_DATA_CLASS[norm_priv]

    raise ValueError(
        f"Cannot determine valid data_class from data_class={data_class!r} and "
        f"privacy_classification={privacy_classification!r}. Failing closed."
    )


def provider_allowed(
    provider: str,
    data_class: str,
    *,
    cloud_consent: bool = False,
    local_profile_llm: Optional[bool] = None,
) -> bool:
    """Enforce data policy per provider.

    Hard Rules:
    - CANDIDATE_PROFILE can NEVER reach any cloud provider under any configuration.
    - USER_BRIEF can only reach cloud providers with explicit cloud_consent=True.
    - Local provider (ollama) for CANDIDATE_PROFILE is controlled by local_profile_llm (default True).
    """
    prov = provider.strip().lower()
    dclass = data_class.strip().upper()
    is_cloud = prov in {"gemini", "cloud"}

    if is_cloud and dclass == "CANDIDATE_PROFILE":
        return False

    if local_profile_llm is None:
        # Keep current local behavior (enabled by default)
        local_profile_llm = os.getenv("NEXORA_LOCAL_PROFILE_LLM", "true").lower() == "true"

    if dclass == "CANDIDATE_PROFILE":
        if is_cloud:
            return False
        return bool(local_profile_llm)

    if dclass == "USER_BRIEF":
        if is_cloud:
            return bool(cloud_consent)
        return True

    if dclass == "PUBLIC_VACANCY":
        return True

    # Unknown data class -> fail closed
    return False


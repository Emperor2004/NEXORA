"""Registry and dispatcher for ATS adapters."""

import os
from typing import Dict, List, Optional
from app.services.ats.base import AtsAdapter, AtsRef
from app.services.ats.greenhouse import GreenhouseAdapter
from app.services.ats.lever import LeverAdapter
from app.services.ats.ashby import AshbyAdapter
from app.services.ats.workable import WorkableAdapter

_ALL_ADAPTERS: Dict[str, AtsAdapter] = {
    "greenhouse": GreenhouseAdapter(),
    "lever": LeverAdapter(),
    "ashby": AshbyAdapter(),
    "workable": WorkableAdapter(),
}


def get_enabled_adapters() -> List[AtsAdapter]:
    """Return adapters enabled via NEXORA_ATS_ADAPTERS environment variable.

    Defaults to all built-in adapters if unset.
    """
    configured = os.getenv("NEXORA_ATS_ADAPTERS")
    if not configured or not configured.strip():
        return list(_ALL_ADAPTERS.values())
    names = [name.strip().lower() for name in configured.split(",") if name.strip()]
    return [_ALL_ADAPTERS[name] for name in names if name in _ALL_ADAPTERS]


def detect_ats(url: str) -> Optional[tuple[AtsAdapter, AtsRef]]:
    """Detect if any enabled ATS adapter matches the given URL."""
    for adapter in get_enabled_adapters():
        ref = adapter.detect(url)
        if ref:
            return adapter, ref
    return None


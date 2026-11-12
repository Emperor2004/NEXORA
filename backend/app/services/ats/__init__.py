"""ATS integration package."""

from app.services.ats.base import AtsAdapter, AtsRef
from app.services.ats.registry import detect_ats, get_enabled_adapters

__all__ = ["AtsAdapter", "AtsRef", "detect_ats", "get_enabled_adapters"]

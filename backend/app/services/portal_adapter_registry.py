"""Provider-independent interfaces and registry for official APIs and portals."""

from typing import Protocol


class ApplicationPortalAdapter(Protocol):
    name: str
    kind: str  # official_api or browser

    def inspect_form(self, application_url: str) -> dict: ...
    def fill_form(self, application_url: str, mappings: list[dict]) -> dict: ...
    def submit(self, application_url: str, *, approved: bool, application_payload: dict) -> dict: ...


class PortalAdapterRegistry:
    def __init__(self):
        self._adapters = {}

    def register(self, adapter):
        name = getattr(adapter, "name", "")
        if not name or name in self._adapters:
            raise ValueError("Portal adapter must have a unique non-empty name.")
        if getattr(adapter, "kind", None) not in {"official_api", "browser"}:
            raise ValueError("Portal adapter kind must be official_api or browser.")
        self._adapters[name] = adapter

    def get(self, name):
        try:
            return self._adapters[name]
        except KeyError as error:
            raise LookupError("No application adapter is configured for this portal.") from error


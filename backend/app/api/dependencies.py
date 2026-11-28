"""Shared API dependencies for NEXORA FastAPI routers."""

import os
from threading import Lock

from app.services.opportunity_store import LocalOpportunityStore
from app.services.portal_adapter_registry import PortalAdapterRegistry
from app.services.portal_policy_service import PortalPolicyService

_STORE_LOCK = Lock()
_STORES: dict[str, LocalOpportunityStore] = {}

application_portal_adapters = PortalAdapterRegistry()
application_portal_policy = PortalPolicyService()


def get_store() -> LocalOpportunityStore:
    """Return a cached LocalOpportunityStore keyed by the active NEXORA_DB_PATH."""
    db_key = os.getenv("NEXORA_DB_PATH", "").strip() or "__default__"
    with _STORE_LOCK:
        store = _STORES.get(db_key)
        if store is None or not store.path.exists():
            store = LocalOpportunityStore()
            _STORES[db_key] = store
        return store


"""Explicit per-origin policy gate for automated portal interaction."""

from urllib.parse import urlparse
import json
import os
import ipaddress


class PortalPolicyService:
    def __init__(self, policies=None):
        if policies is None:
            try:
                policies = json.loads(os.getenv("NEXORA_APPLICATION_PORTAL_POLICIES", "{}"))
            except (TypeError, ValueError):
                policies = {}
        self.policies = policies

    def check(self, url, *, action):
        parsed = urlparse(str(url))
        host = (parsed.hostname or "").casefold()
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = host == "localhost"
        if parsed.scheme.casefold() != "https" and not local:
            return {"allowed": False, "reason": "https_required_for_external_portals"}
        policy = self.policies.get(host)
        if not policy or not policy.get("automation_permitted"):
            return {"allowed": False, "reason": "portal_not_explicitly_allowlisted"}
        if action not in policy.get("allowed_actions", []):
            return {"allowed": False, "reason": "action_not_permitted_for_portal"}
        return {"allowed": True, "reason": "explicit_portal_policy"}


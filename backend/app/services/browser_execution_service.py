"""Isolated browser adapter boundary. Business logic never owns browser sessions."""


class BrowserExecutionService:
    BLOCKED_SIGNALS = ("captcha", "sign in", "log in", "verify you are human", "access denied")

    def __init__(self, *, registry, policy_service):
        self.registry = registry
        self.policy_service = policy_service

    def inspect_form(self, adapter_name, application_url):
        decision = self.policy_service.check(application_url, action="inspect")
        if not decision["allowed"]:
            raise PermissionError(decision["reason"])
        adapter = self.registry.get(adapter_name)
        if adapter.kind != "browser":
            raise ValueError("Selected adapter is not a browser adapter.")
        result = adapter.inspect_form(application_url)
        if result.get("blocked_reason"):
            reason = result["blocked_reason"]
            if reason not in {
                "captcha_detected", "session_expired", "access_restricted",
                "redirect_to_unconfigured_origin",
            }:
                reason = "portal_interaction_blocked"
            raise PermissionError("Portal interaction stopped: " + reason)
        return result

    def fill_form(self, adapter_name, application_url, mappings):
        decision = self.policy_service.check(application_url, action="fill")
        if not decision["allowed"]:
            raise PermissionError(decision["reason"])
        if any(item.get("legal_declaration") for item in mappings):
            mappings = [
                {**item, "value": None} if item.get("legal_declaration") else item
                for item in mappings
            ]
        adapter = self.registry.get(adapter_name)
        if adapter.kind != "browser":
            raise ValueError("Selected adapter is not a browser adapter.")
        result = adapter.fill_form(application_url, mappings)
        return result


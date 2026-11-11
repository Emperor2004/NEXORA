"""Approval-gated submission with explicit confirmation evidence."""

from datetime import datetime, timezone

from app.services.browser_execution_service import BrowserExecutionService

class ApplicationSubmissionService:
    def __init__(self, *, store, registry, policy_service):
        self.store = store
        self.registry = registry
        self.policy_service = policy_service
        self.browser_execution = BrowserExecutionService(
            registry=registry, policy_service=policy_service
        )

    def submit(self, application_id, preparation_id, adapter_name, application_url,
               *, final_confirmation=False):
        if not final_confirmation:
            raise PermissionError("Final per-application submission confirmation is required.")
        application = self.store.get_application(application_id)
        if not application:
            raise KeyError("Application not found")
        preparation = self.store.get_preparation(preparation_id)
        if not preparation or preparation["application_id"] != application_id:
            raise ValueError("Preparation does not belong to this application.")
        approval = self.store.get_approval(application_id, preparation_id)
        if application["status"] != "approved" or not approval:
            raise PermissionError("Explicit approval for this prepared application is required.")
        if approval["payload_digest"] != preparation["payload_digest"]:
            raise PermissionError("Approval is stale; review the current preparation again.")
        adapter = self.registry.get(adapter_name)
        action = "submit_api" if adapter.kind == "official_api" else "submit_browser"
        decision = self.policy_service.check(application_url, action=action)
        if not decision["allowed"]:
            raise PermissionError(decision["reason"])
        if self.store.has_duplicate_submission(application_id, application_url):
            raise ValueError("A matching submission already exists or needs confirmation; verify the portal before retrying.")
        attempt = self.store.create_submission_attempt(application_id, preparation_id, str(application_url))
        submission_started = False
        try:
            mapping = preparation.get("form_mapping", {}).get("mappings", [])
            if any(item.get("legal_declaration") for item in mapping):
                return self.store.finish_submission_attempt(
                    attempt["id"], "submission_failed",
                    failure_reason="legal_declaration_requires_user_action",
                )
            if any(item.get("required") and item.get("value") is None for item in mapping):
                return self.store.finish_submission_attempt(
                    attempt["id"], "submission_failed",
                    failure_reason="required_fields_need_user_input",
                )
            if adapter.kind == "browser":
                if not mapping:
                    raise ValueError("Inspect the form and prepare field mappings before browser submission.")
                fill_result = self.browser_execution.fill_form(
                    adapter_name, application_url, mapping
                )
                if (fill_result.get("session_expired") or fill_result.get("captcha_detected")
                        or fill_result.get("access_restricted") or fill_result.get("blocked_reason")):
                    reason = fill_result.get("blocked_reason")
                    if fill_result.get("session_expired"):
                        reason = "session_expired"
                    elif fill_result.get("captcha_detected"):
                        reason = "captcha_detected"
                    elif fill_result.get("access_restricted"):
                        reason = "access_restricted"
                    if reason not in {
                        "session_expired", "captcha_detected", "access_restricted",
                        "redirect_to_unconfigured_origin",
                    }:
                        reason = "portal_interaction_blocked"
                    return self.store.finish_submission_attempt(
                        attempt["id"], "submission_failed",
                        failure_reason=reason,
                    )
                if fill_result.get("required_fields_missing"):
                    return self.store.finish_submission_attempt(
                        attempt["id"], "submission_failed",
                        failure_reason="required_fields_need_user_input",
                    )
            else:
                fill_result = {}
            submission_started = True
            result = adapter.submit(
                str(application_url), approved=True,
                application_payload={
                    "documents": preparation["documents"],
                    "form_mapping": {
                        **preparation.get("form_mapping", {}),
                        "mappings": [
                            {**item, "value": None} if item.get("legal_declaration") else item
                            for item in mapping
                        ],
                    },
                },
            )
            if result.get("blocked_reason"):
                raise PermissionError(result["blocked_reason"])
            if result.get("definitive_failure"):
                safe_code = result.get("failure_code")
                if safe_code not in {"application_rejected", "validation_failed", "not_open"}:
                    safe_code = "definitive_failure"
                return self.store.finish_submission_attempt(
                    attempt["id"], "submission_failed",
                    evidence=result.get("evidence") or {},
                    failure_reason=safe_code,
                )
            evidence = result.get("evidence") or {}
            for field, limit in (("confirmation_reference", 500), ("confirmation_text", 2000)):
                value = evidence.get(field)
                if value is not None:
                    evidence[field] = str(value).strip()[:limit]
            evidence.update({
                "application_url": str(application_url),
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "adapter": adapter_name,
                "evidence_type": evidence.get(
                    "evidence_type",
                    "portal_confirmation" if adapter.kind == "browser" else "official_api_response",
                ),
                "form_fill": fill_result.get("filled_fields", []),
            })
            if any(
                isinstance(evidence.get(field), str) and evidence[field].strip()
                for field in ("confirmation_reference", "confirmation_text")
            ):
                return self.store.finish_submission_attempt(
                    attempt["id"], "submitted", evidence=evidence
                )
            return self.store.finish_submission_attempt(
                attempt["id"], "confirmation_unavailable",
                evidence=evidence,
                failure_reason="Submission was attempted, but reliable confirmation was unavailable.",
            )
        except TimeoutError:
            return self.store.finish_submission_attempt(
                attempt["id"], "confirmation_unavailable" if submission_started else "submission_failed",
                failure_reason=(
                    "Portal response timed out; verify status before retrying."
                    if submission_started
                    else "Portal timed out before submission was sent."
                ),
            )
        except Exception:
            # Do not include exception text: adapters may embed credentials or form values.
            return self.store.finish_submission_attempt(
                attempt["id"], "confirmation_unavailable" if submission_started else "submission_failed",
                failure_reason=("submission_outcome_unknown" if submission_started else "adapter_or_portal_failure"),
            )


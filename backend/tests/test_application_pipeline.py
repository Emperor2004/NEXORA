import sqlite3
import tempfile
import unittest
from pathlib import Path
from pydantic import ValidationError

from app.services.application_approval_service import ApplicationApprovalService
from app.services.application_submission_service import ApplicationSubmissionService
from app.services.application_workflow_service import ApplicationWorkflowService
from app.schemas.application import CandidateFactInput, SubmissionRequest
from app.services.form_mapping_service import FormMappingService
from app.services.form_understanding_service import FormUnderstandingService
from app.services.opportunity_store import LocalOpportunityStore, MIGRATIONS, SCHEMA_VERSION
from app.services.portal_adapter_registry import PortalAdapterRegistry
from app.services.portal_policy_service import PortalPolicyService


class FakeOfficialAdapter:
    name = "official_test"
    kind = "official_api"

    def __init__(self, result=None, error=None):
        self.result = result or {}
        self.error = error
        self.submit_calls = 0

    def inspect_form(self, application_url):
        return {"fields": []}

    def fill_form(self, application_url, mappings):
        return {"filled_fields": []}

    def submit(self, application_url, *, approved, application_payload):
        self.submit_calls += 1
        if not approved:
            raise AssertionError("Adapter was called without approval")
        if self.error:
            raise self.error
        return self.result


class FakeBrowserAdapter(FakeOfficialAdapter):
    name = "browser_test"
    kind = "browser"

    def __init__(self, fill_result=None, result=None):
        super().__init__(result=result)
        self.fill_result = fill_result or {"filled_fields": []}

    def fill_form(self, application_url, mappings):
        self.mappings = mappings
        return self.fill_result


class ApplicationPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = LocalOpportunityStore(Path(self.temp.name) / "test.sqlite3")
        self.opportunity_id = self.store.save_opportunity({
            "source": {"url": "https://jobs.example.test/ai-intern", "title": "AI Intern"},
            "extraction": {"opportunity_title": "AI Intern", "organization": "Example Lab", "application_url": "https://apply.example.test/ai"},
            "evidence_validation": {"field_validation": {
                "opportunity_title": {"status": "supported_by_source_quote"},
                "organization": {"status": "supported_by_source_quote"},
            }},
        })
        self.application = self.store.create_application(self.opportunity_id)
        self.store.save_candidate_fact("full_name", "Ada Example", verified=True, source_label="Candidate supplied")
        self.store.save_candidate_fact("skills", ["Python", "ML"], verified=True, source_label="Candidate supplied")
        self.store.save_candidate_fact("cgpa", 9.1, verified=False, source_label="Unconfirmed")

    def tearDown(self):
        self.temp.cleanup()

    def _prepare_and_approve(self):
        prepared = ApplicationWorkflowService(store=self.store).prepare(
            self.application["id"],
            [{"field_id": "skills", "label": "skills", "required": True}],
        )
        approval_service = ApplicationApprovalService(self.store)
        approval_service.enqueue(self.application["id"], prepared["id"], prepared["payload_digest"])
        approval = approval_service.approve(
            self.application["id"], prepared["id"], prepared["payload_digest"],
            explicit_confirmation=True,
        )
        return prepared, approval

    def _submission_service(self, adapter, allowed_actions=None):
        registry = PortalAdapterRegistry()
        registry.register(adapter)
        policy = PortalPolicyService({
            "apply.example.test": {
                "automation_permitted": True,
                "allowed_actions": allowed_actions or ["submit_api", "submit_browser", "fill"],
            },
        })
        return ApplicationSubmissionService(store=self.store, registry=registry, policy_service=policy)

    @staticmethod
    def _submit(service, application_id, preparation_id, adapter_name="official_test",
                application_url="https://apply.example.test/ai", final_confirmation=True):
        return service.submit(
            application_id, preparation_id, adapter_name, application_url,
            final_confirmation=final_confirmation,
        )

    def test_preparation_uses_only_confirmed_facts_and_is_digest_versioned(self):
        prepared = ApplicationWorkflowService(store=self.store).prepare(self.application["id"])
        content = prepared["documents"]["resume"]["content"]
        self.assertIn("Ada Example", content)
        self.assertIn("Python, ML", content)
        self.assertNotIn("9.1", content)
        self.assertEqual(len(prepared["payload_digest"]), 64)
        self.assertEqual(self.store.get_application(self.application["id"])["status"], "prepared")

    def test_preparation_rejects_when_no_confirmed_candidate_fact_exists(self):
        with tempfile.TemporaryDirectory() as temp:
            store = LocalOpportunityStore(Path(temp) / "empty.sqlite3")
            opportunity = store.save_opportunity({
                "source": {"url": "https://jobs.example.test/one"},
                "extraction": {"opportunity_title": "Intern"},
            })
            application = store.create_application(opportunity)
            with self.assertRaisesRegex(ValueError, "confirm candidate facts"):
                ApplicationWorkflowService(store=store).prepare(application["id"])

    def test_form_mapping_is_exact_and_never_maps_legal_declarations(self):
        fields = FormUnderstandingService().understand([
            {"field_id": "skills", "label": "Skills", "required": False},
            {"field_id": "agree", "label": "I agree to the terms", "required": True},
        ])
        mappings = FormMappingService().map_fields(fields, self.store.list_candidate_facts(verified_only=True))
        self.assertEqual(mappings[0]["candidate_fact_key"], "skills")
        self.assertIsNone(mappings[1]["value"])
        self.assertTrue(mappings[1]["legal_declaration"])
        self.assertTrue(mappings[1]["requires_user_input"])

    def test_approval_requires_exact_digest_and_explicit_confirmation(self):
        prepared = ApplicationWorkflowService(store=self.store).prepare(self.application["id"])
        service = ApplicationApprovalService(self.store)
        with self.assertRaisesRegex(ValueError, "Explicit confirmation"):
            service.approve(self.application["id"], prepared["id"], prepared["payload_digest"], explicit_confirmation=False)
        service.enqueue(self.application["id"], prepared["id"], prepared["payload_digest"])
        with self.assertRaisesRegex(ValueError, "Prepared content changed"):
            service.approve(self.application["id"], prepared["id"], "0" * 64, explicit_confirmation=True)

    def test_submission_is_blocked_without_approval(self):
        prepared = ApplicationWorkflowService(store=self.store).prepare(self.application["id"])
        service = self._submission_service(FakeOfficialAdapter({"evidence": {"confirmation_reference": "APP-1"}}))
        with self.assertRaisesRegex(PermissionError, "Explicit approval"):
            self._submit(service, self.application["id"], prepared["id"])
        self.assertEqual(self.store.list_submission_attempts(self.application["id"]), [])

    def test_submission_requires_separate_final_confirmation(self):
        prepared, _ = self._prepare_and_approve()
        service = self._submission_service(FakeOfficialAdapter({"evidence": {"confirmation_reference": "APP-1"}}))
        with self.assertRaisesRegex(PermissionError, "Final per-application"):
            self._submit(service, self.application["id"], prepared["id"], final_confirmation=False)
        self.assertEqual(self.store.list_submission_attempts(self.application["id"]), [])

    def test_store_will_not_persist_submitted_without_matching_approval(self):
        prepared = ApplicationWorkflowService(store=self.store).prepare(self.application["id"])
        attempt = self.store.create_submission_attempt(
            self.application["id"], prepared["id"], "https://apply.example.test/ai",
        )
        with self.assertRaisesRegex(ValueError, "current explicit approval"):
            self.store.finish_submission_attempt(
                attempt["id"], "submitted",
                evidence={"confirmation_reference": "APP-1"},
            )
        self.assertEqual(self.store.get_application(self.application["id"])["status"], "prepared")

    def test_only_reliable_confirmation_marks_submitted(self):
        prepared, _ = self._prepare_and_approve()
        service = self._submission_service(FakeOfficialAdapter({"evidence": {"confirmation_reference": "APP-2026-1"}}))
        attempt = self._submit(service, self.application["id"], prepared["id"])
        self.assertEqual(attempt["status"], "submitted")
        self.assertEqual(self.store.get_application(self.application["id"])["status"], "submitted")
        self.assertEqual(attempt["evidence"]["confirmation_reference"], "APP-2026-1")

    def test_missing_confirmation_is_not_reported_as_submitted(self):
        prepared, _ = self._prepare_and_approve()
        service = self._submission_service(FakeOfficialAdapter({"evidence": {}}))
        attempt = self._submit(service, self.application["id"], prepared["id"])
        self.assertEqual(attempt["status"], "confirmation_unavailable")
        self.assertEqual(self.store.get_application(self.application["id"])["status"], "confirmation_unavailable")

    def test_failures_are_recorded_without_sensitive_exception_text(self):
        prepared, _ = self._prepare_and_approve()
        service = self._submission_service(FakeOfficialAdapter(error=RuntimeError("token=secret")))
        attempt = self._submit(service, self.application["id"], prepared["id"])
        self.assertEqual(attempt["status"], "confirmation_unavailable")
        self.assertEqual(attempt["failure_reason"], "submission_outcome_unknown")
        self.assertNotIn("secret", attempt["failure_reason"])

    def test_portal_policy_blocks_unlisted_or_disallowed_submit(self):
        prepared, _ = self._prepare_and_approve()
        service = self._submission_service(FakeOfficialAdapter(), allowed_actions=["inspect"])
        with self.assertRaisesRegex(PermissionError, "action_not_permitted"):
            self._submit(service, self.application["id"], prepared["id"])
        self.assertEqual(self.store.list_submission_attempts(self.application["id"]), [])

    def test_browser_session_expiration_stops_submission(self):
        prepared, _ = self._prepare_and_approve()
        adapter = FakeBrowserAdapter(fill_result={"session_expired": True})
        service = self._submission_service(adapter)
        attempt = self._submit(service, self.application["id"], prepared["id"], "browser_test")
        self.assertEqual(attempt["status"], "submission_failed")
        self.assertEqual(self.store.get_application(self.application["id"])["status"], "submission_failed")

    def test_legal_declarations_are_never_automatically_agreed_to(self):
        prepared = ApplicationWorkflowService(store=self.store).prepare(
            self.application["id"],
            [{"field_id": "terms", "label": "I agree to the terms", "required": True}],
        )
        approvals = ApplicationApprovalService(self.store)
        approvals.enqueue(self.application["id"], prepared["id"], prepared["payload_digest"])
        approvals.approve(
            self.application["id"], prepared["id"], prepared["payload_digest"],
            explicit_confirmation=True,
        )
        adapter = FakeOfficialAdapter({"evidence": {"confirmation_reference": "SHOULD-NOT-SUBMIT"}})
        service = self._submission_service(adapter)
        attempt = self._submit(service, self.application["id"], prepared["id"])
        self.assertEqual(attempt["status"], "submission_failed")
        self.assertEqual(attempt["failure_reason"], "legal_declaration_requires_user_action")
        self.assertEqual(adapter.submit_calls, 0)

    def test_failed_attempt_can_be_reapproved_but_uncertain_submission_is_not_retried(self):
        prepared, _ = self._prepare_and_approve()
        failing = self._submission_service(FakeOfficialAdapter({
            "definitive_failure": True, "failure_code": "application_rejected",
        }))
        failed = self._submit(failing, self.application["id"], prepared["id"])
        self.assertEqual(failed["status"], "submission_failed")
        approval_service = ApplicationApprovalService(self.store)
        approval_service.enqueue(self.application["id"], prepared["id"], prepared["payload_digest"])
        approval = approval_service.approve(
            self.application["id"], prepared["id"], prepared["payload_digest"], explicit_confirmation=True,
        )
        self.assertTrue(approval["id"])
        uncertain = self._submission_service(FakeOfficialAdapter({"evidence": {}}))
        self._submit(uncertain, self.application["id"], prepared["id"])
        with self.assertRaisesRegex(PermissionError, "Explicit approval"):
            self._submit(uncertain, self.application["id"], prepared["id"])

    def test_duplicate_destination_is_blocked_across_tracked_applications(self):
        prepared, _ = self._prepare_and_approve()
        service = self._submission_service(FakeOfficialAdapter({"evidence": {"confirmation_reference": "REF"}}))
        self._submit(service, self.application["id"], prepared["id"])
        another_opportunity = self.store.save_opportunity({
            "source": {"url": "https://jobs.example.test/another"},
            "extraction": {"opportunity_title": "Another Internship"},
        })
        another_app = self.store.create_application(another_opportunity)
        self.store.save_candidate_fact("email", "ada@example.test", verified=True)
        another_prep = ApplicationWorkflowService(store=self.store).prepare(another_app["id"])
        approval_service = ApplicationApprovalService(self.store)
        approval_service.enqueue(another_app["id"], another_prep["id"], another_prep["payload_digest"])
        approval_service.approve(
            another_app["id"], another_prep["id"], another_prep["payload_digest"], explicit_confirmation=True,
        )
        with self.assertRaisesRegex(ValueError, "matching submission"):
            self._submit(service, another_app["id"], another_prep["id"])

    def test_generic_status_api_cannot_claim_submitted(self):
        with self.assertRaisesRegex(ValueError, "reliable submission evidence"):
            self.store.update_application(self.application["id"], "submitted")

    def test_candidate_facts_and_application_urls_reject_embedded_credentials(self):
        with self.assertRaises(ValidationError):
            CandidateFactInput(fact_key="api_token", value="secret", verified=True)
        with self.assertRaises(ValidationError):
            SubmissionRequest(
                preparation_id="prep", adapter_name="official_test",
                application_url="https://user:password@apply.example.test/submit",
            )
        with self.assertRaises(ValidationError):
            SubmissionRequest(
                preparation_id="prep", adapter_name="official_test",
                application_url="https://apply.example.test/submit?access_token=secret",
            )
        with self.assertRaises(ValidationError):
            SubmissionRequest(
                preparation_id="prep", adapter_name="official_test",
                application_url="http://apply.example.test/submit",
            )

    def test_existing_schema_v1_database_migrates_without_losing_applications(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "legacy.sqlite3"
            connection = sqlite3.connect(path)
            for statement in MIGRATIONS[1]:
                connection.execute(statement)
            connection.execute("PRAGMA user_version = 1")
            connection.commit()
            connection.close()
            store = LocalOpportunityStore(path)
            connection = sqlite3.connect(path)
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            connection.close()
            self.assertEqual(version, SCHEMA_VERSION)
            self.assertIn("candidate_facts", tables)
            self.assertIsNotNone(store)


if __name__ == "__main__":
    unittest.main()

"""Bind explicit approval to one immutable preparation revision."""


class ApplicationApprovalService:
    def __init__(self, store):
        self.store = store

    def enqueue(self, application_id, preparation_id, payload_digest):
        application = self.store.get_application(application_id)
        if not application:
            raise KeyError("Application not found")
        preparation = self.store.get_preparation(preparation_id)
        if not preparation or preparation["application_id"] != application_id:
            raise ValueError("Preparation does not belong to this application.")
        if preparation["payload_digest"] != payload_digest:
            raise ValueError("Preparation changed; preview the latest revision before requesting approval.")
        if application["status"] not in {"prepared", "submission_failed"}:
            raise ValueError("Application is not eligible to enter the approval queue.")
        if application["status"] != "awaiting_approval":
            self.store.update_application(application_id, "awaiting_approval", "Queued for application-specific user approval")
        return {"application_id": application_id, "preparation_id": preparation_id,
                "payload_digest": payload_digest, "status": "awaiting_approval"}

    def approve(self, application_id, preparation_id, payload_digest, *, explicit_confirmation):
        if not explicit_confirmation:
            raise ValueError("Explicit confirmation is required for this application.")
        application = self.store.get_application(application_id)
        if not application:
            raise KeyError("Application not found")
        preparation = self.store.get_preparation(preparation_id)
        if not preparation or preparation["application_id"] != application_id:
            raise ValueError("Preparation does not belong to this application.")
        if preparation["payload_digest"] != payload_digest:
            raise ValueError("Prepared content changed; review the latest preview before approval.")
        if application["status"] != "awaiting_approval":
            raise ValueError("Application is not ready for approval.")
        approval = self.store.approve_preparation(application_id, preparation_id, payload_digest)
        if application["status"] != "approved":
            self.store.update_application(application_id, "approved", "User explicitly approved this application")
        return approval


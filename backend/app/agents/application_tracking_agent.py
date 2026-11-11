"""Read-only projection of persisted application lifecycle and submission evidence."""


class ApplicationTrackingAgent:
    def __init__(self, store):
        self.store = store

    def track(self, application_id):
        application = self.store.get_application(application_id)
        if not application:
            raise KeyError("Application not found")
        return {
            "application": application,
            "preparation": self.store.latest_preparation(application_id),
            "submission_attempts": self.store.list_submission_attempts(application_id),
        }


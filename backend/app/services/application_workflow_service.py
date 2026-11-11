"""Coordinates application preparation without mixing it into discovery workflows."""

from app.agents.application_preparation_agent import ApplicationPreparationAgent
from app.services.form_mapping_service import FormMappingService
from app.services.form_understanding_service import FormUnderstandingService


class ApplicationWorkflowService:
    def __init__(self, *, store, preparation_agent=None):
        self.store = store
        self.preparation_agent = preparation_agent or ApplicationPreparationAgent()

    def prepare(self, application_id, application_questions=()):
        application = self.store.get_application(application_id)
        if not application:
            raise KeyError("Application not found")
        opportunity = self.store.get_opportunity(application["opportunity_id"])
        if not opportunity:
            raise KeyError("Opportunity not found")
        candidate_facts = self.store.list_candidate_facts()
        fields = FormUnderstandingService().understand(application_questions)
        mappings = FormMappingService().map_fields(fields, candidate_facts)
        questions = [
            {**field, "candidate_fact_key": mapping["candidate_fact_key"]}
            for field, mapping in zip(fields, mappings)
        ]
        result = self.preparation_agent.prepare(
            application=application,
            opportunity=opportunity,
            candidate_facts=candidate_facts,
            questions=questions,
        )
        if application["status"] == "interested":
            self.store.update_application(application_id, "preparing", "Application preparation started")
        record = self.store.save_preparation(
            application_id, result["payload_digest"], result["documents"],
            {"fields": fields, "mappings": mappings},
        )
        self.store.update_application(application_id, "prepared", "Application materials are ready for review")
        return record


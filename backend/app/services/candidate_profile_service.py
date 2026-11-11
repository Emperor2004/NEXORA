"""Local candidate fact storage; only user-confirmed facts are application-ready."""


class CandidateProfileService:
    def __init__(self, store):
        self.store = store

    def update_facts(self, facts):
        for fact in facts:
            self.store.save_candidate_fact(
                fact.fact_key, fact.value, verified=fact.verified,
                source_label=fact.source_label, evidence_quote=fact.evidence_quote,
            )
        return self.list_facts()

    def list_facts(self, *, verified_only=False):
        return self.store.list_candidate_facts(verified_only=verified_only)


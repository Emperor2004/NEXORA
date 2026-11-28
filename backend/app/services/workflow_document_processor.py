"""Retrieve and process one discovered vacancy page."""

import os

from app.agents.opportunity_extraction_agent import extract_opportunity
from app.agents.registry import get_agent_profile
from app.services.agent_runtime import create_agent_task, run_agent_task
from app.services.document_extraction_service import extract_document
from app.services.eligibility_service import assess_eligibility
from app.services.opportunity_store import LocalOpportunityStore
from app.services.ranking_service import rank_opportunity
from app.services.search_service import normalize_url
from app.services.verification_service import assess_verification
from app.services.verification_aggregator import aggregate_verification
from app.services.company_research_service import CompanyResearchService
from app.services.extraction_cascade import ExtractionCascade, to_extraction
from app.services.workflow_matching import identity_for


def _build_cascade_fallback_record(
    *,
    document: dict,
    source_url: str,
    title: str,
    candidate_metadata: dict | None,
    discovery_result: dict | None,
) -> dict:
    """Build an opportunity record using deterministic T1/T2 cascade when LLM extraction is unavailable."""
    cascade = process_document_with_cascade(
        raw_html=document.get("extracted_text", ""),
        url=source_url,
    )
    fields = dict(cascade.get("fields") or {})
    evidence = dict(cascade.get("evidence") or {})
    meta = candidate_metadata or {}
    discovery = discovery_result or {}

    if not fields.get("title"):
        fields["title"] = meta.get("candidate_title") or discovery.get("title") or title
    if not fields.get("employer"):
        domain = discovery.get("domain") or ""
        fields["employer"] = meta.get("candidate_organization") or discovery.get("publisher") or domain
    if not fields.get("location") and meta.get("candidate_location"):
        fields["location"] = meta["candidate_location"]

    extraction_obj = to_extraction(
        {**fields, "evidence": evidence},
        document_kind="individual_announcement",
    )
    return {
        "source": {
            "url": source_url,
            "adapter": discovery.get("source_adapter", "web"),
            "source_type": discovery.get("source_type", "other_domain"),
            "official_domain": bool(discovery.get("official_domain", False)),
        },
        "extraction": extraction_obj.model_dump(mode="json"),
    }


def process_document_with_cascade(raw_html: str, url: str | None = None) -> dict:
    """Cascade extraction processing that checks content cache and merges T1/T2 deterministic extractions."""
    cascade = ExtractionCascade()
    return cascade.extract(raw_html=raw_html, url=url)



class WorkflowDocumentProcessor:
    """Own mutable per-run document state and vacancy-level processing."""

    def __init__(self, *, workflow_id, candidate_profile, max_results,
                 parent_task_id=None, store=None):
        self.workflow_id = workflow_id
        self.candidate_profile = candidate_profile
        self.max_results = max_results
        # max_results is a target for accepted vacancies, not a fetch ceiling.
        # Search results often include home pages and programme brochures, so
        # inspect a bounded surplus of sources to find individual postings.
        self.max_attempts = min(30, max(9, max_results * 3))
        self.parent_task_id = parent_task_id
        self.store = store or LocalOpportunityStore()
        # The workflow facade injects live public search. Standalone processor
        # use stays deterministic and offline unless a researcher is supplied.
        self.company_research = CompanyResearchService(searcher=lambda _query: [])
        self.agent_runs = []
        self.output_records = []
        self.errors = []
        self.retrieved_documents = []
        self.listing_match_review = []
        self.seen_sources = set()
        self.attempted_urls = set()
        self.seen_opportunities = set()
        self.attempted_documents = 0

    def has_capacity(self):
        accepted = sum(bool(item.get("ranking")) for item in self.output_records)
        return self.attempted_documents < self.max_attempts and accepted < self.max_results

    def set_company_research(self, service):
        """Inject the workflow's live researcher; isolated processor runs stay offline."""
        self.company_research = service

    def process(self, url, title, source_type, *, candidate_metadata=None,
                discovery_result=None):
        key = normalize_url(url)
        if key and key in self.attempted_urls:
            return False
        if not self.has_capacity():
            return False

        self.attempted_documents += 1
        if key:
            self.attempted_urls.add(key)
        try:
            document = extract_document(url)
            self.retrieved_documents.append({
                "requested_url": url,
                "final_url": document.get("final_url"),
                "fetch_status": document.get("fetch_status"),
                "extraction_status": document.get("extraction_status"),
                "characters_extracted": len(document.get("extracted_text", "")),
            })
            if (document.get("extraction_status") != "extracted"
                    or not document.get("extracted_text", "").strip()):
                self.errors.append({
                    "stage": "fetch_or_text_extraction",
                    "url": url,
                    "error": document.get("error") or document.get("fetch_status"),
                })
                return False

            extractor_profile = get_agent_profile("opportunity_extractor")
            source_url = document.get("final_url") or url

            use_cascade = os.getenv("NEXORA_CASCADE_EXTRACTION", "false").lower() == "true"
            cascade_res = None
            if use_cascade:
                try:
                    cascade_res = process_document_with_cascade(
                        raw_html=document.get("extracted_text", ""),
                        url=source_url,
                    )
                except Exception:
                    pass

            task = create_agent_task(
                "opportunity_extractor",
                self.workflow_id,
                {
                    "source_text": document["extracted_text"],
                    "source_url": source_url,
                    "source_title": title,
                    "source_type": source_type,
                    "candidate_metadata": candidate_metadata,
                },
                parent_task_id=self.parent_task_id,
                input_reference_ids=[source_url],
                privacy_classification="public_source_content",
            )
            result = run_agent_task(
                task,
                lambda payload: extract_opportunity(
                    **payload,
                    timeout_seconds=extractor_profile.timeout_seconds,
                    max_output_tokens=extractor_profile.max_output_tokens,
                    allowed_providers=extractor_profile.allowed_providers,
                ),
            )
            self.agent_runs.append(result.model_dump(mode="json"))
            if result.status != "succeeded":
                record = _build_cascade_fallback_record(
                    document=document,
                    source_url=source_url,
                    title=title,
                    candidate_metadata=candidate_metadata,
                    discovery_result=discovery_result,
                )
            else:
                record = result.structured_output
            discovery = discovery_result or {}
            record["source"].update({
                "requested_url": url,
                "final_url": document.get("final_url"),
                "fetch_status": document.get("fetch_status"),
                "extraction_status": document.get("extraction_status"),
                "original_source_url": url,
                "discovery_source": {
                    "adapter": discovery.get("source_adapter", "unknown"),
                    "query_categories": discovery.get("matched_query_categories", []),
                    "search_types": discovery.get("matched_search_types", []),
                    "search_result_url": discovery.get("original_source_url", url),
                    "search_result_title": discovery.get("title", title),
                },
            })

            if record.get("extraction", {}).get("document_kind") != "individual_announcement":
                self.output_records.append(record)
                return False

            extraction = record.get("extraction", {})
            missing_identity = [
                field for field in ("opportunity_title", "organization")
                if not str(extraction.get(field) or "").strip()
            ]
            if missing_identity:
                record["record_status"] = "needs_human_review"
                record["quality_review_reasons"] = [
                    "Missing required vacancy identity: " + ", ".join(missing_identity)
                ]
                self.output_records.append(record)
                self.errors.append({
                    "stage": "extraction_validation",
                    "url": url,
                    "error": "Individual announcement lacked a title or organization; it was not ranked or saved as an opportunity.",
                })
                return False

            identity = identity_for(extraction, key)
            if identity in self.seen_opportunities:
                self._add_duplicate_source(identity, url, discovery)
                return False

            self.seen_opportunities.add(identity)
            # Targeted public-source cross-check. Search snippets remain
            # explicitly unverified evidence leads and never become a verdict.
            research = self.company_research.research(
                extraction.get("organization") or "",
                extraction.get("opportunity_title") or "",
                source_url,
            )
            research_matches = [
                {
                    "url": source["url"],
                    "organization": extraction.get("organization"),
                    "title": extraction.get("opportunity_title"),
                    "official_domain_match": source.get("official_domain_match", False),
                    "evidence_quote": source.get("snippet") or source.get("title"),
                    "source_adapter": source.get("source_adapter"),
                    "evidence_status": source.get("evidence_status"),
                }
                for source in research.get("sources", [])
                if source.get("corroborates_posting")
            ]

            # Legacy verification assessment augmented with independent research.
            verification = assess_verification(
                record,
                corroborating_sources=research_matches,
                source_text=document.get("extracted_text", ""),
            )
            verification["company_research"] = research
            # Parallel verification aggregator (runs alongside legacy and reports diffs)
            try:
                agg = aggregate_verification(
                    employer=record.get("extraction", {}).get("organization"),
                    canonical_domain=research.get("known_employer_domain"),
                    apply_url=record.get("extraction", {}).get("application_url") or url,
                    text=document.get("extracted_text", ""),
                )
                verification["verification_aggregator_review_level"] = agg.get("review_level")
                verification["verification_aggregator_diff"] = (
                    agg.get("review_level") != verification.get("fraud_risk", {}).get("level")
                )
            except Exception:
                pass

            record["verification_status"] = verification["verification_status"]
            record["verification"] = verification
            record["eligibility"] = assess_eligibility(record, self.candidate_profile)
            record["ranking"] = rank_opportunity(record, self.candidate_profile)
            record["opportunity_id"] = self.store.save_opportunity(record)
            self.output_records.append(record)
            return True
        except Exception as error:
            self.errors.append({
                "stage": "verify_extract_assess_rank",
                "url": url,
                "error": f"{type(error).__name__}: {str(error)[:500]}",
            })
            return False

    def _add_duplicate_source(self, identity, url, discovery):
        for existing in self.output_records:
            if identity_for(existing.get("extraction", {})) != identity:
                continue
            sources = existing.setdefault("source_records", [])
            sources.append({
                "url": url,
                "adapter": discovery.get("source_adapter", "unknown"),
            })
            self.store.save_opportunity(existing)
            return

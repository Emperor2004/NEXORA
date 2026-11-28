"""Multi-Tier Extraction Cascade and Extraction Cache.

Cascade Tiers:
- T1: Structured (JSON-LD, ATS JSON) [Free, Deterministic]
- T2: Heuristics & RegEx [Free, Deterministic]
- T3: Local Ollama (JSON-schema constrained) [Free, Local]
- T4: Gemini Cloud [Quota Escalation Only]

Field-level merging with cross-tier contradiction detection.
"""

import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.schemas.opportunity import EvidenceItem, OpportunityExtraction
from app.services.heuristic_extractor import extract_heuristics
from app.services.opportunity_store import LocalOpportunityStore
from app.services.structured_extractors.jsonld import extract_job_posting_jsonld
from app.services.text_cleaning import clean_html_text

logger = logging.getLogger("nexora.extraction_cascade")

SCHEMA_VERSION = "2.0"
EXTRACTOR_VERSION = "2.0"
PROMPT_VERSION = EXTRACTOR_VERSION

FIELD_MAP: Dict[str, str] = {
    "title": "opportunity_title",
    "employer": "organization",
    "location": "location",
    "remote_policy": "work_mode",
    "stipend": "stipend",
    "duration": "duration",
    "deadline": "application_deadline",
}


def to_extraction(
    candidate: Dict[str, Any],
    document_kind: str = "individual_announcement",
) -> OpportunityExtraction:
    """Map a candidate dictionary to an OpportunityExtraction schema instance."""
    fields: Dict[str, Any] = {"document_kind": document_kind}
    evidence_items: List[EvidenceItem] = []
    cand_evidence = candidate.get("evidence", {})

    for src_k, target_k in FIELD_MAP.items():
        val = candidate.get(src_k)
        if val is not None:
            fields[target_k] = val
            quote = None
            src_loc = "page content"
            if isinstance(cand_evidence, dict):
                ev_val = cand_evidence.get(src_k)
                if isinstance(ev_val, dict):
                    quote = ev_val.get("quote")
                    src_loc = ev_val.get("source_location") or "page content"
                elif ev_val:
                    quote = str(ev_val)
            if not quote:
                quote = str(val)
            evidence_items.append(
                EvidenceItem(
                    field_name=target_k,
                    source_location=src_loc,
                    quote=quote,
                )
            )

    for k in OpportunityExtraction.model_fields.keys():
        if k in ("document_kind", "evidence", "extraction_notes"):
            continue
        if k in candidate and k not in fields:
            val = candidate[k]
            if val is not None:
                fields[k] = val
                quote = None
                src_loc = "page content"
                if isinstance(cand_evidence, dict):
                    ev_val = cand_evidence.get(k)
                    if isinstance(ev_val, dict):
                        quote = ev_val.get("quote")
                        src_loc = ev_val.get("source_location") or "page content"
                    elif ev_val:
                        quote = str(ev_val)
                if not quote:
                    quote = str(val)
                evidence_items.append(
                    EvidenceItem(
                        field_name=k,
                        source_location=src_loc,
                        quote=quote,
                    )
                )

    if isinstance(candidate.get("evidence"), list):
        for item in candidate["evidence"]:
            if isinstance(item, EvidenceItem):
                evidence_items.append(item)
            elif isinstance(item, dict) and "field_name" in item and "quote" in item:
                evidence_items.append(
                    EvidenceItem(
                        field_name=item["field_name"],
                        source_location=item.get("source_location", "page content"),
                        quote=item["quote"],
                    )
                )

    fields["evidence"] = evidence_items
    return OpportunityExtraction(**fields)


class ExtractionCascade:
    def __init__(self, store: Optional[LocalOpportunityStore] = None):
        self.store = store or LocalOpportunityStore()

    def _compute_content_hash(self, text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def get_cached(
        self,
        content_hash: str,
        mode: str = "cascade",
        tier: Optional[str] = None,
        extractor_version: str = EXTRACTOR_VERSION,
    ) -> Optional[Dict[str, Any]]:
        effective_mode = tier if tier is not None else mode
        with self.store._connect() as conn:
            row = conn.execute(
                "SELECT output_json FROM extraction_cache "
                "WHERE content_hash = ? AND schema_version = ? AND prompt_version = ? AND tier = ?",
                (content_hash, SCHEMA_VERSION, extractor_version, effective_mode),
            ).fetchone()
            if row:
                return json.loads(row["output_json"])
        return None

    def save_cache(
        self,
        content_hash: str,
        mode: str = "cascade",
        output: Optional[Dict[str, Any]] = None,
        evidence_ok: int = 1,
        extractor_version: str = EXTRACTOR_VERSION,
        model_id: str = "deterministic",
        tier: Optional[str] = None,
    ):
        effective_mode = tier if tier is not None else mode
        now = datetime.now(timezone.utc).isoformat()
        with self.store._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO extraction_cache "
                "(content_hash, schema_version, prompt_version, model_id, tier, output_json, evidence_ok, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    content_hash,
                    SCHEMA_VERSION,
                    extractor_version,
                    model_id,
                    effective_mode,
                    json.dumps(output or {}),
                    int(evidence_ok),
                    now,
                ),
            )

    def candidates(
        self, raw_html: str, url: Optional[str] = None
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Extract deterministic candidates without calling any LLM.

        Two JobPostings on one page skips T1 (returns empty list for t1).
        """
        t1_results = extract_job_posting_jsonld(raw_html)
        if len(t1_results) == 1:
            t1 = t1_results
        else:
            t1 = []

        cleaned_text = clean_html_text(raw_html)
        t2_res = extract_heuristics(cleaned_text)
        t2 = [t2_res] if t2_res and t2_res.get("fields") else []

        return {
            "t1": t1,
            "t2": t2,
        }

    def extract(
        self,
        raw_html: str,
        url: Optional[str] = None,
        allow_ollama: bool = False,
        allow_gemini: bool = False,
        llm_service: Any = None,
    ) -> Dict[str, Any]:
        """Execute tiered extraction with field-level merge and conflict flagging."""
        cleaned_text = clean_html_text(raw_html)
        content_hash = self._compute_content_hash(cleaned_text)

        # Check cache
        cached = self.get_cached(content_hash, mode="cascade")
        if cached:
            cached["from_cache"] = True
            return cached

        final_fields: Dict[str, Any] = {}
        final_evidence: Dict[str, Any] = {}
        provenance: Dict[str, str] = {}
        conflicts: Dict[str, List[Dict[str, Any]]] = {}

        # ---------------------------------------------------------
        # T1: Structured Extractor (JSON-LD)
        # ---------------------------------------------------------
        t1_results = extract_job_posting_jsonld(raw_html)
        if t1_results:
            t1 = t1_results[0]
            for f in ("title", "employer", "location", "remote_policy", "stipend", "duration", "deadline"):
                val = t1.get(f)
                if val:
                    final_fields[f] = val
                    final_evidence[f] = t1.get("evidence", {}).get(f) or val
                    provenance[f] = "t1_structured"

        # ---------------------------------------------------------
        # T2: Heuristic Extractor
        # ---------------------------------------------------------
        t2_res = extract_heuristics(cleaned_text)
        t2_fields = t2_res.get("fields", {})
        t2_evidence = t2_res.get("evidence", {})

        for f, val in t2_fields.items():
            if not val:
                continue
            if f not in final_fields:
                final_fields[f] = val
                final_evidence[f] = t2_evidence.get(f)
                provenance[f] = "t2_heuristic"
            else:
                existing = final_fields[f]
                if str(existing).strip().lower() != str(val).strip().lower():
                    conflicts[f] = [
                        {"tier": provenance[f], "value": existing},
                        {"tier": "t2_heuristic", "value": val},
                    ]

        llm_called = False

        result = {
            "fields": final_fields,
            "evidence": final_evidence,
            "provenance": provenance,
            "conflicts": conflicts,
            "content_hash": content_hash,
            "llm_called": llm_called,
            "from_cache": False,
        }

        # Cache final merged cascade result
        self.save_cache(content_hash, mode="cascade", output=result)
        return result

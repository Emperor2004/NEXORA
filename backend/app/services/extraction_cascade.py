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
from typing import Any, Dict, List, Optional, Tuple

from app.services.heuristic_extractor import extract_heuristics
from app.services.opportunity_store import LocalOpportunityStore
from app.services.structured_extractors.jsonld import extract_job_posting_jsonld
from app.services.text_cleaning import clean_html_text

logger = logging.getLogger("nexora.extraction_cascade")

SCHEMA_VERSION = "2.0"
PROMPT_VERSION = "1.0"


class ExtractionCascade:
    def __init__(self, store: Optional[LocalOpportunityStore] = None):
        self.store = store or LocalOpportunityStore()

    def _compute_content_hash(self, text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def get_cached(self, content_hash: str, tier: str = "cascade") -> Optional[Dict[str, Any]]:
        with self.store._connect() as conn:
            row = conn.execute(
                "SELECT output_json FROM extraction_cache "
                "WHERE content_hash = ? AND schema_version = ? AND prompt_version = ? AND tier = ?",
                (content_hash, SCHEMA_VERSION, PROMPT_VERSION, tier)
            ).fetchone()
            if row:
                return json.loads(row["output_json"])
        return None

    def save_cache(self, content_hash: str, tier: str, output: Dict[str, Any], model_id: str = "deterministic"):
        now = datetime.now(timezone.utc).isoformat()
        with self.store._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO extraction_cache "
                "(content_hash, schema_version, prompt_version, model_id, tier, output_json, evidence_ok, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (content_hash, SCHEMA_VERSION, PROMPT_VERSION, model_id, tier, json.dumps(output), 1, now)
            )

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
        cached = self.get_cached(content_hash, tier="cascade")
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
                # Contradiction check between T1 and T2
                existing = final_fields[f]
                if str(existing).strip().lower() != str(val).strip().lower():
                    # Flag conflict rather than silently overwriting
                    conflicts[f] = [
                        {"tier": provenance[f], "value": existing},
                        {"tier": "t2_heuristic", "value": val},
                    ]

        # Stop escalation if primary core fields are already satisfied
        has_core = bool(final_fields.get("title") and final_fields.get("employer"))
        llm_called = False

        # ---------------------------------------------------------
        # T3 / T4 Escalation (Ollama / Gemini) only if core missing
        # ---------------------------------------------------------
        if not has_core and (allow_ollama or allow_gemini) and llm_service:
            # Fallback to LLM extraction service if configured
            llm_called = True
            try:
                llm_output = llm_service.extract_structured(cleaned_text)
                for f, val in llm_output.get("fields", {}).items():
                    if val and f not in final_fields:
                        final_fields[f] = val
                        final_evidence[f] = llm_output.get("evidence", {}).get(f)
                        provenance[f] = "t3_t4_llm"
            except Exception as e:
                logger.warning(f"LLM escalation failed: {e}")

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
        self.save_cache(content_hash, tier="cascade", output=result)
        return result


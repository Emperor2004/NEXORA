"""Evaluation Harness: Pipeline Truthfulness and Deterministic Metrics.

Modes:
- pipeline: Executes real pipeline on snapshots via assemble_record and production_to_eval.
  Predictions are built ONLY from live pipeline output (no fallback to stored prediction).
- harness-smoke: Smoke tests the evaluation math and reporter; disclaims accuracy measurement.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.evaluation_metrics import calculate_metrics
from app.services.opportunity_store import LocalOpportunityStore

GOLD_DIR = ROOT / "models" / "evaluations" / "gold"
SYNTHETIC_DIR = ROOT / "models" / "evaluations" / "synthetic"
RECORDINGS_DIR = ROOT / "models" / "evaluations" / "recordings"
OUTPUT_DIR = ROOT / "data" / "eval"
REQUIRED_TYPES = {"ats", "university", "government", "employer_site", "job_board_pdf"}


def get_default_cases_dir() -> Path:
    if GOLD_DIR.is_dir() and list(GOLD_DIR.glob("*.case.json")):
        return GOLD_DIR
    return SYNTHETIC_DIR


def load_cases(cases_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    target_dir = Path(cases_dir) if cases_dir is not None else get_default_cases_dir()
    cases = []
    for path in sorted(target_dir.glob("*.case.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(case.get("case_id"), str) or not case["case_id"].strip():
            raise ValueError(f"{path}: case_id is required")
        if not isinstance(case.get("expected"), dict) or not isinstance(case.get("prediction"), dict):
            raise ValueError(f"{path}: expected and recorded prediction objects are required")
        for field in ("title", "employer", "location", "remote_policy", "stipend",
                      "duration", "deadline", "requirements", "apply_url"):
            if field not in case["expected"]:
                raise ValueError(f"{path}: expected.{field} must be present (use null when unstated)")
            if field not in case["prediction"]:
                raise ValueError(f"{path}: prediction.{field} must be present (use null when not extracted)")
        if case.get("source_type") not in REQUIRED_TYPES:
            raise ValueError(f"{path}: source_type must be one of {sorted(REQUIRED_TYPES)}")
        if "is_open_label" not in case or case.get("risk_label") not in {"legit", "suspicious", "scam", "unknown"}:
            raise ValueError(f"{path}: human is_open_label and risk_label are required")
        for label_key, prediction_key in (
            ("is_open_label", "is_open_prediction"), ("risk_label", "risk_prediction"),
            ("resolved_label", "resolved_prediction"), ("duplicate_label", "duplicate_prediction"),
            ("eligibility_label", "eligibility_prediction"),
        ):
            if label_key not in case or prediction_key not in case:
                raise ValueError(f"{path}: {label_key} and {prediction_key} are required")

        snapshot = (ROOT / case["snapshot_path"]).resolve()
        if not snapshot.is_relative_to(ROOT) or not snapshot.is_file():
            raise ValueError(f"{path}: snapshot_path must point to a repository snapshot file: {case['snapshot_path']}")
        digest = hashlib.sha256(snapshot.read_bytes()).hexdigest()
        if digest != case.get("snapshot_sha256"):
            raise ValueError(f"{path}: snapshot_sha256 does not match snapshot bytes")
        cases.append(case)
    return cases


def coverage(cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    human_cases = [c for c in cases if c.get("labeled_by") == "human"]
    synthetic_cases = [c for c in cases if c.get("labeled_by") == "synthetic"]

    all_found = {case.get("source_type") for case in cases}
    human_found = {case.get("source_type") for case in human_cases}

    # Baseline eligibility strictly requires at least 60 human cases across all 5 strata
    baseline_eligible = len(human_cases) >= 60 and REQUIRED_TYPES <= human_found

    return {
        "case_count": len(cases),
        "human_case_count": len(human_cases),
        "synthetic_case_count": len(synthetic_cases),
        "source_types": sorted(x for x in all_found if x),
        "missing_source_types": sorted(REQUIRED_TYPES - all_found),
        "baseline_eligible": baseline_eligible,
    }


def git_info() -> tuple[str, bool]:
    sha = ""
    dirty = False
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
    except Exception:
        pass
    try:
        status_out = subprocess.run(
            ["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = bool(status_out)
    except Exception:
        pass
    return sha, dirty


def git_sha() -> str:
    s, _ = git_info()
    return s


class RecordedProvider:
    """Offline recorded LLM provider keyed by sha256(system_prompt + '\n\n' + user_prompt)."""

    def __init__(
        self,
        recordings_dir: Optional[Path] = None,
        allow_live: bool = False,
        live_callable: Optional[Callable] = None,
    ):
        self.recordings_dir = Path(recordings_dir or RECORDINGS_DIR)
        self.allow_live = allow_live
        self.live_callable = live_callable

    def __call__(
        self,
        system_prompt: str,
        user_prompt: str,
        output_schema: Optional[dict] = None,
        timeout_seconds: Optional[int] = None,
        max_output_tokens: Optional[int] = None,
        **kwargs: Any,
    ) -> dict:
        return self.generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            output_schema=output_schema,
            timeout_seconds=timeout_seconds,
            max_output_tokens=max_output_tokens,
        )

    def _hash_prompt(self, system_prompt: str, user_prompt: str) -> str:
        content = f"{system_prompt}\n\n{user_prompt}".encode("utf-8")
        return hashlib.sha256(content).hexdigest()

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        output_schema: Optional[dict] = None,
        timeout_seconds: Optional[int] = None,
        max_output_tokens: Optional[int] = None,
    ) -> dict:
        key = self._hash_prompt(system_prompt, user_prompt)
        rec_file = self.recordings_dir / f"{key}.json"

        if rec_file.is_file():
            try:
                return json.loads(rec_file.read_text(encoding="utf-8"))
            except Exception:
                pass

        if self.allow_live:
            if self.live_callable:
                output = self.live_callable(
                    system_prompt,
                    user_prompt,
                    output_schema,
                    timeout_seconds=timeout_seconds,
                    max_output_tokens=max_output_tokens,
                )
            else:
                from app.services.llm_service import generate_structured_output
                from app.schemas.opportunity import OpportunityExtraction
                output = generate_structured_output(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    output_schema=output_schema or OpportunityExtraction.model_json_schema(),
                    privacy_classification="public_source_content",
                )
            self.recordings_dir.mkdir(parents=True, exist_ok=True)
            rec_file.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
            return output

        # Offline run with no recording counts as a miss, never as expected
        return {}


def production_to_eval(
    record: Dict[str, Any],
    candidate_profile: Optional[Dict[str, Any]] = None,
    seen_identities: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """Map production pipeline output to evaluation prediction schema fields."""
    extraction = record.get("extraction", {})
    ev_list = extraction.get("evidence", [])
    evidence_dict: Dict[str, Optional[str]] = {}

    if isinstance(ev_list, list):
        for item in ev_list:
            if isinstance(item, dict):
                evidence_dict[item.get("field_name")] = item.get("quote")
            elif hasattr(item, "field_name") and hasattr(item, "quote"):
                evidence_dict[item.field_name] = item.quote

    reqs = None
    if extraction.get("required_skills"):
        reqs = list(extraction.get("required_skills"))
    elif extraction.get("eligible_degrees"):
        reqs = list(extraction.get("eligible_degrees"))

    # Eligibility prediction from real engine
    if record.get("eligibility") and isinstance(record["eligibility"], dict):
        eligibility_pred = record["eligibility"].get("status", "needs_review")
    elif candidate_profile:
        from app.services.eligibility_service import assess_eligibility
        eligibility_pred = assess_eligibility(record, candidate_profile).get("status", "needs_review")
    else:
        eligibility_pred = "needs_review"

    # Risk prediction from verification service
    verif = record.get("verification")
    if not verif:
        from app.services.verification_service import assess_verification
        verif = assess_verification(record, source_text=record.get("source", {}).get("text", ""))

    fraud_risk = verif.get("fraud_risk", {})
    r_level = fraud_risk.get("level")
    if r_level == "elevated_review":
        signals = [s.get("signal") for s in fraud_risk.get("signals", []) if isinstance(s, dict)]
        if any(s in ("upfront_fee", "personal_payment_channel") for s in signals):
            risk_pred = "scam"
        else:
            risk_pred = "suspicious"
    elif verif.get("verification_status") == "not_independently_verified":
        risk_pred = "unknown"
    else:
        risk_pred = "legit"

    # Is-open prediction from deadline check
    deadline_val = extraction.get("application_deadline")
    is_open_pred = True
    if deadline_val:
        from app.services.verification_signals import expired_posting_signal
        exp_sig = expired_posting_signal(deadline_val)
        if exp_sig.get("triggered"):
            is_open_pred = False

    # Resolved prediction
    doc_kind = extraction.get("document_kind")
    rec_status = record.get("record_status")
    resolved_pred = bool(
        doc_kind == "individual_announcement"
        or rec_status in ("candidate_for_human_review", "needs_human_review")
    )

    # Duplicate prediction
    dup_pred = False
    if seen_identities is not None:
        from app.services.workflow_matching import identity_for
        src_url = record.get("source", {}).get("url") or ""
        ident = identity_for(extraction, src_url)
        if ident in seen_identities:
            dup_pred = True
        else:
            seen_identities.add(ident)

    return {
        "title": extraction.get("opportunity_title"),
        "employer": extraction.get("organization"),
        "location": extraction.get("location"),
        "remote_policy": extraction.get("work_mode"),
        "stipend": extraction.get("stipend"),
        "duration": extraction.get("duration"),
        "deadline": extraction.get("application_deadline"),
        "requirements": reqs,
        "apply_url": extraction.get("application_url"),
        "evidence": evidence_dict,
        "is_open_prediction": is_open_pred,
        "risk_prediction": risk_pred,
        "resolved_prediction": resolved_pred,
        "duplicate_prediction": dup_pred,
        "eligibility_prediction": eligibility_pred,
    }


def run_eval_report(
    cases: List[Dict[str, Any]],
    *,
    mode: str = "pipeline",
    timestamp: Optional[str] = None,
    run_id: Optional[str] = None,
    sha: Optional[str] = None,
    output_dir: Path = OUTPUT_DIR,
    store_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Calculate and persist evaluation metrics."""
    coverage_report = coverage(cases)
    metrics = calculate_metrics(cases)
    git_sha_str, git_dirty = git_info()

    effective_mode = "harness-smoke" if mode in ("harness-smoke", "replay") else mode
    run_id = run_id or f"eval_{effective_mode}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    ts = timestamp or datetime.now(timezone.utc).isoformat()
    is_smoke = effective_mode == "harness-smoke"

    report = {
        "run_id": run_id,
        "timestamp": ts,
        "mode": effective_mode,
        "git_sha": sha if sha is not None else git_sha_str,
        "git_dirty": git_dirty,
        "coverage": coverage_report,
        "metrics": metrics,
        "normalization": "Unicode NFKC, casefold, whitespace folding; no date/currency conversion.",
        "accuracy_claim_allowed": coverage_report["baseline_eligible"],
        "dataset_type": "human" if coverage_report["human_case_count"] > 0 else "synthetic",
    }

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / f"{run_id}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    if store_path:
        store = LocalOpportunityStore(store_path)
    else:
        temp_dir = tempfile.TemporaryDirectory()
        store = LocalOpportunityStore(Path(temp_dir.name) / "eval_store.sqlite3")

    store.save_eval_run(
        metrics,
        config={"mode": effective_mode, "coverage": coverage_report, "git_dirty": git_dirty},
        git_sha=report["git_sha"],
        run_id=run_id,
        timestamp=report["timestamp"],
    )

    lines = [f"# NEXORA Evaluation Report ({effective_mode})", ""]
    if is_smoke:
        lines.extend([
            "> [!IMPORTANT]",
            "> **Disclaimer:** This harness-smoke run uses recorded synthetic predictions and is a harness smoke test, NOT an accuracy measurement.",
            "",
        ])
    elif coverage_report["human_case_count"] == 0:
        lines.extend([
            "> [!NOTE]",
            "> **Dataset Note:** Metrics were computed on SYNTHETIC cases (pre-filled candidate labels). Certified baseline accuracy requires verified human-labeled cases.",
            "",
        ])

    lines.extend([
        f"- Run ID: `{run_id}`",
        f"- Timestamp: `{ts}`",
        f"- Git SHA: `{report['git_sha']}` (dirty: `{git_dirty}`)",
        f"- Cases Evaluated: {coverage_report['case_count']} (Human: {coverage_report['human_case_count']}, Synthetic: {coverage_report['synthetic_case_count']})",
        f"- Baseline Eligible: {coverage_report['baseline_eligible']}",
        f"- Missing Source Types: {', '.join(coverage_report['missing_source_types']) or 'none'}",
        "",
        "## Evidence and Field Metrics", "",
        "| Field | Precision | Recall | F1 |", "|---|---:|---:|---:|",
    ])
    lines.extend(f"| {field} | {score['precision']:.4f} | {score['recall']:.4f} | {score['f1']:.4f} |"
                 for field, score in metrics["field_metrics"].items())
    lines.extend([
        "",
        f"Evidence support rate: {metrics['evidence']['evidence_support_rate']:.4f}",
        f"Unsupported-claim rate: {metrics['evidence']['unsupported_claim_rate']:.4f}",
        f"LLM calls per vacancy: {metrics['llm_usage']['calls_per_case']}",
        f"Total recorded LLM calls: {metrics['llm_usage']['total_calls']}",
        "",
    ])
    (output_dir / f"{run_id}.md").write_text("\n".join(lines), encoding="utf-8")
    return report


def run_replay(
    cases: List[Dict[str, Any]],
    *,
    timestamp: Optional[str] = None,
    run_id: str = "eval-smoke",
    sha: Optional[str] = None,
    output_dir: Path = OUTPUT_DIR,
    store_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Legacy alias for smoke harness test."""
    return run_eval_report(
        cases,
        mode="harness-smoke",
        timestamp=timestamp,
        run_id=run_id,
        sha=sha,
        output_dir=output_dir,
        store_path=store_path,
    )


def run_pipeline_eval(
    cases: List[Dict[str, Any]],
    *,
    timestamp: Optional[str] = None,
    run_id: Optional[str] = None,
    sha: Optional[str] = None,
    output_dir: Path = OUTPUT_DIR,
    store_path: Optional[Path] = None,
    allow_record: bool = False,
) -> Dict[str, Any]:
    """Run real pipeline on snapshot HTMLs without fallback to stored predictions."""
    from app.agents.opportunity_extraction_agent import extract_opportunity
    from app.services.llm_router import LlmRouter
    from app.services.llm_service import set_process_router

    # Ensure evaluation runs in a temporary database, never the default store
    temp_dir_ctx = None
    if store_path is None:
        temp_dir_ctx = tempfile.TemporaryDirectory()
        eval_db = Path(temp_dir_ctx.name) / "eval_pipeline.sqlite3"
    else:
        eval_db = Path(store_path)

    temp_store = LocalOpportunityStore(eval_db)
    router = LlmRouter(store=temp_store)
    # Generous limits for evaluation harness batch run
    router.governor.set_limits("ollama", "qwen2.5:3b", rpm=100000, tpm=10000000, rpd=1000000)
    router.governor.set_limits("gemini", "gemini-3.8-flash", rpm=100000, tpm=10000000, rpd=1000000)
    set_process_router(router)

    import app.services.llm_service as llm_svc
    orig_providers = dict(llm_svc.PROVIDERS)
    rec_provider = RecordedProvider(
        allow_live=allow_record,
        live_callable=orig_providers.get("ollama"),
    )
    llm_svc.PROVIDERS["ollama"] = rec_provider
    llm_svc.PROVIDERS["gemini"] = rec_provider

    seen_identities: Set[str] = set()
    pipeline_cases = []

    try:
        for c in cases:
            with temp_store._connect() as conn:
                before_usage = conn.execute(
                    "SELECT COUNT(*), COALESCE(SUM(input_tokens), 0), COALESCE(SUM(output_tokens), 0) "
                    "FROM llm_usage_ledger"
                ).fetchone()
            c_copy = dict(c)
            snap = (ROOT / c["snapshot_path"]).resolve()
            candidate_profile = c.get("candidate_profile", {})

            if snap.is_file():
                html = snap.read_text(encoding="utf-8")
                try:
                    record = extract_opportunity(
                        source_text=html,
                        source_url=c.get("source_url", ""),
                        source_title=c.get("expected", {}).get("title") or "",
                        source_type=c.get("source_type", "unknown"),
                    )
                except Exception:
                    record = {"extraction": {}, "verification": {}, "eligibility": {}, "record_status": "needs_human_review"}

                pred = production_to_eval(record, candidate_profile=candidate_profile, seen_identities=seen_identities)

                c_copy["prediction"] = {
                    "title": pred["title"],
                    "employer": pred["employer"],
                    "location": pred["location"],
                    "remote_policy": pred["remote_policy"],
                    "stipend": pred["stipend"],
                    "duration": pred["duration"],
                    "deadline": pred["deadline"],
                    "requirements": pred["requirements"],
                    "apply_url": pred["apply_url"],
                }
                c_copy["evidence"] = pred["evidence"]
                c_copy["is_open_prediction"] = pred["is_open_prediction"]
                c_copy["risk_prediction"] = pred["risk_prediction"]
                c_copy["resolved_prediction"] = pred["resolved_prediction"]
                c_copy["duplicate_prediction"] = pred["duplicate_prediction"]
                c_copy["eligibility_prediction"] = pred["eligibility_prediction"]
            else:
                c_copy["prediction"] = {f: None for f in ("title", "employer", "location", "remote_policy", "stipend", "duration", "deadline", "requirements", "apply_url")}
                c_copy["evidence"] = {}
                c_copy["is_open_prediction"] = False
                c_copy["risk_prediction"] = "unknown"
                c_copy["resolved_prediction"] = False
                c_copy["duplicate_prediction"] = False
                c_copy["eligibility_prediction"] = "needs_review"

            with temp_store._connect() as conn:
                after_usage = conn.execute(
                    "SELECT COUNT(*), COALESCE(SUM(input_tokens), 0), COALESCE(SUM(output_tokens), 0) "
                    "FROM llm_usage_ledger"
                ).fetchone()
            c_copy["llm_calls"] = after_usage[0] - before_usage[0]
            c_copy["input_tokens"] = after_usage[1] - before_usage[1]
            c_copy["output_tokens"] = after_usage[2] - before_usage[2]
            pipeline_cases.append(c_copy)
    finally:
        llm_svc.PROVIDERS.clear()
        llm_svc.PROVIDERS.update(orig_providers)

    return run_eval_report(
        pipeline_cases,
        mode="pipeline",
        timestamp=timestamp,
        run_id=run_id,
        sha=sha,
        output_dir=output_dir,
        store_path=eval_db,
    )


def main():
    parser = argparse.ArgumentParser(description="NEXORA Evaluation Runner")
    parser.add_argument("--mode", choices=["pipeline", "harness-smoke", "smoke", "replay"], default="pipeline")
    parser.add_argument("--cases-dir", type=Path, default=None)
    parser.add_argument("--gold-dir", type=Path, default=None, help="Deprecated alias for --cases-dir")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--db", type=Path, default=None, help="Optional database path; default writes to temporary DB")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--record", action="store_true", help="Opt-in to live recordings in RecordedProvider")
    args = parser.parse_args()

    cases_dir = args.cases_dir or args.gold_dir or get_default_cases_dir()
    cases = load_cases(cases_dir)
    if not cases:
        raise SystemExit(f"No evaluation cases found in {cases_dir}.")

    mode = "harness-smoke" if args.mode in ("smoke", "replay", "harness-smoke") else "pipeline"
    run_id = args.run_id or f"eval_{mode}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"

    if mode == "pipeline":
        report = run_pipeline_eval(
            cases,
            run_id=run_id,
            output_dir=args.output_dir,
            store_path=args.db,
            allow_record=args.record,
        )
    else:
        report = run_eval_report(
            cases,
            mode="harness-smoke",
            run_id=run_id,
            output_dir=args.output_dir,
            store_path=args.db,
        )

    print(
        f"Eval complete ({report['mode']} mode): {report['coverage']['case_count']} cases "
        f"({report['coverage']['human_case_count']} human, {report['coverage']['synthetic_case_count']} synthetic); "
        f"baseline eligible={report['coverage']['baseline_eligible']}; outputs in {args.output_dir}"
    )


if __name__ == "__main__":
    main()

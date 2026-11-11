"""Replay deterministic metrics from human-labeled gold cases and recorded outputs."""

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.evaluation_metrics import calculate_metrics
from app.services.opportunity_store import LocalOpportunityStore


GOLD_DIR = ROOT / "models" / "evaluations" / "gold"
OUTPUT_DIR = ROOT / "data" / "eval"
REQUIRED_TYPES = {"ats", "university", "government", "employer_site", "job_board_pdf"}


def load_cases(gold_dir=GOLD_DIR):
    cases = []
    for path in sorted(Path(gold_dir).glob("*.case.json")):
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
        if not isinstance(case.get("candidate_profile"), dict) or not isinstance(case.get("llm_calls"), int):
            raise ValueError(f"{path}: synthetic candidate_profile and integer llm_calls are required")
        snapshot = (ROOT / case["snapshot_path"]).resolve()
        if not snapshot.is_relative_to(ROOT) or not snapshot.is_file():
            raise ValueError(f"{path}: snapshot_path must point to a repository snapshot file")
        digest = hashlib.sha256(snapshot.read_bytes()).hexdigest()
        if digest != case.get("snapshot_sha256"):
            raise ValueError(f"{path}: snapshot_sha256 does not match snapshot bytes")
        cases.append(case)
    return cases


def coverage(cases):
    found = {case.get("source_type") for case in cases}
    return {"case_count": len(cases), "source_types": sorted(x for x in found if x),
            "missing_source_types": sorted(REQUIRED_TYPES - found),
            "baseline_eligible": len(cases) >= 60 and REQUIRED_TYPES <= found}


def git_sha():
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def run_replay(cases, *, timestamp=None, run_id="eval-replay", sha=None, output_dir=OUTPUT_DIR,
               store_path=None):
    coverage_report = coverage(cases)
    metrics = calculate_metrics(cases)
    report = {
        "run_id": run_id,
        "timestamp": timestamp or datetime.now(timezone.utc).isoformat(),
        "mode": "replay",
        "git_sha": git_sha() if sha is None else sha,
        "coverage": coverage_report,
        "metrics": metrics,
        "normalization": "Unicode NFKC, casefold, whitespace folding; no date/currency conversion.",
        "accuracy_claim_allowed": coverage_report["baseline_eligible"],
    }
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / f"{run_id}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if store_path:
        store = LocalOpportunityStore(store_path)
    else:
        store = LocalOpportunityStore()
    store.save_eval_run(metrics, config={"mode": "replay", "coverage": coverage_report},
                        git_sha=report["git_sha"], run_id=run_id, timestamp=report["timestamp"])
    lines = ["# NEXORA Evaluation Replay", "", f"- Run: `{run_id}`",
             f"- Cases: {coverage_report['case_count']}",
             f"- Baseline eligible: {coverage_report['baseline_eligible']}",
             f"- Missing source types: {', '.join(coverage_report['missing_source_types']) or 'none'}",
             "", "This replay uses recorded predictions and human-provided labels; it calls no model.",
             "", "## Evidence and field metrics", "",
             "| Field | Precision | Recall | F1 |", "|---|---:|---:|---:|"]
    lines.extend(f"| {field} | {score['precision']:.4f} | {score['recall']:.4f} | {score['f1']:.4f} |"
                 for field, score in metrics["field_metrics"].items())
    lines.extend(["", f"Evidence support rate: {metrics['evidence']['evidence_support_rate']:.4f}",
                  f"Unsupported-claim rate: {metrics['evidence']['unsupported_claim_rate']:.4f}",
                  f"LLM calls per vacancy: {metrics['llm_usage']['calls_per_case']}",
                  f"Cases with recorded LLM usage: {metrics['llm_usage']['measured_case_count']}", ""])
    (output_dir / f"{run_id}.md").write_text("\n".join(lines), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["replay"], default="replay")
    parser.add_argument("--gold-dir", type=Path, default=GOLD_DIR)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--db", type=Path, default=None)
    parser.add_argument("--run-id", default=None)
    args = parser.parse_args()
    cases = load_cases(args.gold_dir)
    if not cases:
        raise SystemExit("No gold cases found; baseline cannot be computed.")
    run_id = args.run_id or datetime.now(timezone.utc).strftime("eval_%Y%m%dT%H%M%SZ")
    report = run_replay(cases, run_id=run_id, output_dir=args.output_dir, store_path=args.db)
    print(f"Replay complete: {report['coverage']['case_count']} cases; baseline eligible="
          f"{report['coverage']['baseline_eligible']}; outputs in {args.output_dir}")


if __name__ == "__main__":
    main()

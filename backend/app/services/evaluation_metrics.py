"""Deterministic metrics for replaying maintainer-labeled evaluation cases.

Normalization is intentionally conservative: Unicode compatibility form,
case folding, and whitespace folding only. Dates/currencies are not guessed or
converted because ambiguous formats need a dataset-specific explicit policy.
"""

import re
import unicodedata


GOLD_FIELDS = (
    "title", "employer", "location", "remote_policy", "stipend", "duration",
    "deadline", "requirements", "apply_url",
)


def normalize_value(value):
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        return tuple(normalize_value(item) for item in value)
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    return re.sub(r"\s+", " ", text).strip()


def _prf(tp, fp, fn):
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1,
            "tp": tp, "fp": fp, "fn": fn}


def field_metrics(cases, fields=GOLD_FIELDS):
    results = {}
    for field in fields:
        tp = fp = fn = 0
        for case in cases:
            expected = normalize_value(case.get("expected", {}).get(field))
            predicted = normalize_value(case.get("prediction", {}).get(field))
            if expected is not None and predicted == expected:
                tp += 1
            elif predicted is not None:
                fp += 1
                if expected is not None:
                    fn += 1
            elif expected is not None:
                fn += 1
        results[field] = _prf(tp, fp, fn)
    return results


def evidence_metrics(cases):
    populated = supported = 0
    for case in cases:
        source = normalize_value(case.get("snapshot_text", "")) or ""
        for field, value in case.get("prediction", {}).items():
            if value is None:
                continue
            populated += 1
            quote = normalize_value(case.get("evidence", {}).get(field))
            if quote and quote in source:
                supported += 1
    return {
        "evidence_support_rate": supported / populated if populated else 0.0,
        "unsupported_claim_rate": (populated - supported) / populated if populated else 0.0,
        "supported_fields": supported,
        "populated_fields": populated,
    }


def boolean_accuracy(cases, expected_key, prediction_key):
    pairs = [
        (case[expected_key], case[prediction_key])
        for case in cases
        if expected_key in case and prediction_key in case
    ]
    return {
        "accuracy": sum(expected == predicted for expected, predicted in pairs) / len(pairs)
        if pairs else None,
        "labeled_count": len(pairs),
    }


def classification_metrics(cases, expected_key, prediction_key, labels):
    labeled = [case for case in cases if expected_key in case and prediction_key in case]
    per_label = {}
    for label in labels:
        tp = sum(c[expected_key] == label and c[prediction_key] == label for c in labeled)
        fp = sum(c[expected_key] != label and c[prediction_key] == label for c in labeled)
        fn = sum(c[expected_key] == label and c[prediction_key] != label for c in labeled)
        per_label[label] = _prf(tp, fp, fn)
    return {
        "labeled_count": len(labeled),
        "accuracy": sum(case[expected_key] == case[prediction_key] for case in labeled) / len(labeled)
        if labeled else None,
        "per_label": per_label,
    }


def usage_metrics(cases):
    available = [case for case in cases if isinstance(case.get("llm_calls"), int)]
    total_calls = sum(case["llm_calls"] for case in available)
    return {
        "measured_case_count": len(available),
        "total_calls": total_calls,
        "calls_per_case": total_calls / len(available) if available else None,
        "input_tokens": sum(case.get("input_tokens", 0) for case in available),
        "output_tokens": sum(case.get("output_tokens", 0) for case in available),
    }


def calculate_metrics(cases):
    cases = list(cases)
    return {
        "case_count": len(cases),
        "field_metrics": field_metrics(cases),
        "evidence": evidence_metrics(cases),
        "open_status": boolean_accuracy(cases, "is_open_label", "is_open_prediction"),
        "resolve_to_vacancy": classification_metrics(cases, "resolved_label", "resolved_prediction",
                                                      [True, False]),
        "dedup": classification_metrics(cases, "duplicate_label", "duplicate_prediction", [True, False]),
        "eligibility": classification_metrics(cases, "eligibility_label", "eligibility_prediction",
                                               ["eligible", "ineligible", "needs_review"]),
        "risk_signals": classification_metrics(cases, "risk_label", "risk_prediction",
                                                ["legit", "suspicious", "scam", "unknown"]),
        "llm_usage": usage_metrics(cases),
    }

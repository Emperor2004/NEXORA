"""Script to calibrate ranking weights against synthetic pairwise preference fixtures.
Reports pairwise ordering accuracy.
"""

from pathlib import Path
import sys
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services.eligibility_service import assess_eligibility
from app.services.ranking_service import rank_opportunity


def run_calibration():
    fixture_path = ROOT.parent / "models" / "calibration" / "pairwise_preferences.yaml"
    if not fixture_path.exists():
        print(f"Error: Fixture file {fixture_path} not found.")
        sys.exit(1)

    with open(fixture_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    profile = data.get("profiles", [{}])[0]
    opportunities = data.get("opportunities", {})
    pairs = data.get("pairs", [])

    correct_pairs = 0
    total_pairs = len(pairs)

    print(f"Running ranking calibration on {total_pairs} pairs with profile '{profile.get('id')}':\n")

    for i, pair in enumerate(pairs, 1):
        pref_id = pair["preferred"]
        other_id = pair["other"]
        reason = pair.get("reason", "")

        opp_pref = opportunities.get(pref_id)
        opp_other = opportunities.get(other_id)

        # Assess eligibility first
        pref_elig = assess_eligibility({"extraction": opp_pref}, profile)
        other_elig = assess_eligibility({"extraction": opp_other}, profile)

        # Rank
        pref_rank = rank_opportunity({"extraction": opp_pref, "eligibility": pref_elig}, profile)
        other_rank = rank_opportunity({"extraction": opp_other, "eligibility": other_elig}, profile)

        is_correct = pref_rank["score"] >= other_rank["score"]
        if is_correct:
            correct_pairs += 1

        mark = "✓" if is_correct else "✗"
        print(f"Pair {i} [{mark}]: '{pref_id}' ({pref_rank['score']}) vs '{other_id}' ({other_rank['score']}) - {reason}")

    accuracy = correct_pairs / total_pairs if total_pairs else 0.0
    print(f"\nCalibration Result: {correct_pairs}/{total_pairs} pairs ordered correctly ({accuracy:.1%})")
    return accuracy


if __name__ == "__main__":
    acc = run_calibration()
    if acc < 0.8:
        sys.exit(1)


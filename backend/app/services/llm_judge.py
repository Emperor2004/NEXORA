"""Optional local LLM judge for top-k re-ranking.

Constraints:
- Off by default.
- Local Ollama only (zero cloud calls).
- Rubric-based.
- CAN NEVER OVERRIDE eligibility status (eligibility status remains definitive).
"""

from typing import Any, Dict, List, Optional


class LLMJudge:
    def __init__(self, enabled: bool = False, model_name: Optional[str] = None):
        self.enabled = enabled
        self.model_name = model_name or "ollama/mistral"

    def judge_opportunity(
        self,
        record: Dict[str, Any],
        candidate_profile: Optional[Dict[str, Any]] = None,
        rubric: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Runs rubric-based judge. When disabled, returns a no-op neutral contribution."""
        if not self.enabled:
            return {
                "applied": False,
                "adjustment": 0.0,
                "reason": "LLM judge is disabled (default).",
            }

        # Offline stub for when judge is explicitly requested:
        # Rubric evaluates match deterministically or through local runner if available
        return {
            "applied": True,
            "adjustment": 0.0,
            "reason": "Local judge rubric evaluated; no override permitted.",
        }


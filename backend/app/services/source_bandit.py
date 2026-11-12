"""Thompson Sampling Multi-Armed Bandit for empirical source allocation.

Uses Beta priors over valid vacancy rates per source, persisted in SQLite source_stats.
Includes an exploration floor to ensure no source is permanently starved.
"""

import logging
import random
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from app.services.opportunity_store import LocalOpportunityStore

logger = logging.getLogger("nexora.source_bandit")


class SourceBandit:
    def __init__(
        self,
        store: Optional[LocalOpportunityStore] = None,
        exploration_floor: float = 0.10,
        rng: Optional[random.Random] = None,
    ):
        self.store = store or LocalOpportunityStore()
        self.exploration_floor = exploration_floor
        self.rng = rng or random.Random()

    def _get_stats(self, source_id: str) -> Tuple[float, float, int, int]:
        with self.store._connect() as conn:
            row = conn.execute(
                "SELECT alpha, beta, queries, valid_vacancies FROM source_stats WHERE source_id = ?",
                (source_id,)
            ).fetchone()
            if row:
                return float(row["alpha"]), float(row["beta"]), int(row["queries"]), int(row["valid_vacancies"])
        return 1.0, 1.0, 0, 0

    def select_source(self, candidate_sources: List[str]) -> str:
        """Select a source using Thompson Sampling with an epsilon exploration floor."""
        if not candidate_sources:
            raise ValueError("No candidate sources provided")

        # Exploration floor check: randomly pick uniformly with probability epsilon
        if self.rng.random() < self.exploration_floor:
            return self.rng.choice(candidate_sources)

        best_sample = -1.0
        best_source = candidate_sources[0]

        for source in candidate_sources:
            alpha, beta_val, _, _ = self._get_stats(source)
            # Sample from Beta distribution
            sample = self.rng.betavariate(alpha, beta_val)
            if sample > best_sample:
                best_sample = sample
                best_source = source

        return best_source

    def record_trial(self, source_id: str, resolved: int, valid_vacancies: int, failed: int = 0):
        """Update Beta distribution and trial counts."""
        alpha, beta_val, queries, current_valid = self._get_stats(source_id)

        # Successes increment alpha, zero-yield queries increment beta
        successes = valid_vacancies
        failures = 1 if valid_vacancies == 0 else 0

        new_alpha = alpha + successes
        new_beta = beta_val + failures
        new_queries = queries + 1
        new_valid = current_valid + valid_vacancies
        now = datetime.now(timezone.utc).isoformat()

        with self.store._connect() as conn:
            conn.execute(
                "INSERT INTO source_stats (source_id, queries, resolved, valid_vacancies, failures, alpha, beta, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(source_id) DO UPDATE SET "
                "queries = ?, resolved = resolved + ?, valid_vacancies = ?, failures = failures + ?, "
                "alpha = ?, beta = ?, updated_at = ?",
                (source_id, new_queries, resolved, new_valid, failed, new_alpha, new_beta, now,
                 new_queries, resolved, new_valid, failed, new_alpha, new_beta, now)
            )


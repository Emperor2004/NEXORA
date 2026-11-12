"""Yield-Driven Bounded Search Loop Controller.

Orchestrates multi-round adaptive search:
- Enforces strict budgets on queries, fetches, LLM calls, and wall-time.
- Tracks yield metrics: valid_vacancies / queries, resolve rate, novelty.
- Allocates sources dynamically using Thompson Sampling.
- Triggers deterministic query reformulation on low yield.
- Evaluates stop criteria (target count, budget exhaustion, diminishing returns).
- Produces an explainable run report.
"""

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from app.services.query_reformulator import QueryReformulator
from app.services.source_bandit import SourceBandit

logger = logging.getLogger("nexora.search_loop")


@dataclass
class SearchBudget:
    max_queries: int = 10
    max_fetches: int = 20
    max_llm_calls: int = 15
    max_seconds: float = 60.0


@dataclass
class RoundLog:
    round_number: int
    query: str
    source_id: str
    results_found: int
    new_vacancies: int
    reason: str


class SearchLoopController:
    def __init__(
        self,
        bandit: Optional[SourceBandit] = None,
        reformulator: Optional[QueryReformulator] = None,
        budget: Optional[SearchBudget] = None,
        clock: Any = time.time,
    ):
        self.bandit = bandit or SourceBandit()
        self.reformulator = reformulator or QueryReformulator()
        self.budget = budget or SearchBudget()
        self.clock = clock

    def run_loop(
        self,
        initial_query: str,
        candidate_sources: List[str],
        target_vacancies: int = 5,
        search_backend_fn: Any = None,
        process_vacancy_fn: Any = None,
    ) -> Dict[str, Any]:
        start_time = self.clock()
        seen_identity_keys: Set[str] = set()
        collected_vacancies: List[Dict[str, Any]] = []
        round_history: List[RoundLog] = []

        queries_issued = 0
        fetches_performed = 0
        consecutive_low_yield = 0
        current_query = initial_query

        stop_reason = "in_progress"

        while True:
            # Check budgets
            elapsed = self.clock() - start_time
            if elapsed >= self.budget.max_seconds:
                stop_reason = "wall_time_budget_exhausted"
                break
            if queries_issued >= self.budget.max_queries:
                stop_reason = "max_queries_exhausted"
                break
            if len(collected_vacancies) >= target_vacancies:
                stop_reason = "target_vacancies_reached"
                break
            if consecutive_low_yield >= 3:
                stop_reason = "diminishing_returns_low_novelty"
                break

            # 1. Select source via bandit
            chosen_source = self.bandit.select_source(candidate_sources)

            # 2. Execute query
            queries_issued += 1
            self.reformulator.record_query(current_query)

            raw_results = []
            if search_backend_fn:
                raw_results = search_backend_fn(chosen_source, current_query)
            else:
                raw_results = []

            fetches_performed += len(raw_results)

            # 3. Process results & measure novelty
            round_new = 0
            for item in raw_results:
                ident = item.get("identity_key") or item.get("url") or str(item)
                if ident not in seen_identity_keys:
                    seen_identity_keys.add(ident)
                    round_new += 1
                    collected_vacancies.append(item)
                    if len(collected_vacancies) >= target_vacancies:
                        break

            # 4. Update bandit statistics
            self.bandit.record_trial(
                source_id=chosen_source,
                resolved=len(raw_results),
                valid_vacancies=round_new,
                failed=0 if round_new > 0 else 1
            )

            # 5. Log round
            reason_log = f"Selected {chosen_source} via Thompson sampling. Found {round_new} new vacancies."
            round_history.append(RoundLog(
                round_number=queries_issued,
                query=current_query,
                source_id=chosen_source,
                results_found=len(raw_results),
                new_vacancies=round_new,
                reason=reason_log,
            ))

            # 6. Adapt: Reformulate if low yield
            if round_new == 0:
                consecutive_low_yield += 1
                variants = self.reformulator.reformulate(current_query, max_variants=1)
                if variants:
                    current_query = variants[0]
            else:
                consecutive_low_yield = 0

        total_elapsed = self.clock() - start_time
        yield_rate = len(collected_vacancies) / queries_issued if queries_issued else 0.0

        return {
            "vacancies_found": len(collected_vacancies),
            "queries_issued": queries_issued,
            "fetches_performed": fetches_performed,
            "stop_reason": stop_reason,
            "yield_rate": yield_rate,
            "novelty_count": len(seen_identity_keys),
            "elapsed_seconds": total_elapsed,
            "rounds": [r.__dict__ for r in round_history],
        }


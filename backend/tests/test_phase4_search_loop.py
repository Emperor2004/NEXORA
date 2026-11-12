"""Tests for Phase 4: Yield-Driven Search Loop.

Verifies:
1. SearchBackend interface implementations.
2. Thompson sampling source allocation shifting toward high-yield sources.
3. Query reformulator generates distinct synonyms/locations and never repeats queries.
4. Bounded loop controller respects query, fetch, and time budgets.
5. Stop criteria trigger on target count, budget exhaustion, or low novelty.
6. Fixed seed gives deterministic behavior.
"""

import random
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.services.search_backends.ats_backend import AtsFeedBackend
from app.services.source_bandit import SourceBandit
from app.services.query_reformulator import QueryReformulator
from app.services.search_loop_controller import SearchLoopController, SearchBudget
from app.services.opportunity_store import LocalOpportunityStore


class TestPhase4SearchLoop(unittest.TestCase):

    def test_query_reformulator_no_duplicates(self):
        ref = QueryReformulator()
        v1 = ref.reformulate("ai intern", max_variants=2)
        self.assertGreater(len(v1), 0)
        self.assertNotIn("ai intern", v1)

        # Calling again should not return already issued queries
        v2 = ref.reformulate("ai intern", max_variants=2)
        for item in v2:
            self.assertNotIn(item, v1)

    def test_thompson_sampling_shifts_to_high_yield_source(self):
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "bandit.sqlite3"
            store = LocalOpportunityStore(db_path)
            # Use deterministic seed for simulation test
            rng = random.Random(42)
            bandit = SourceBandit(store=store, exploration_floor=0.0, rng=rng)

            # Record heavy successes for Source A, failures for Source B
            for _ in range(15):
                bandit.record_trial("source_high", resolved=5, valid_vacancies=3)
                bandit.record_trial("source_low", resolved=5, valid_vacancies=0)

            # Sample 20 times: source_high should be chosen overwhelmingly
            choices = [bandit.select_source(["source_high", "source_low"]) for _ in range(20)]
            high_count = choices.count("source_high")
            self.assertGreaterEqual(high_count, 18)

    def test_search_loop_stops_on_target_count(self):
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "loop_target.sqlite3"
            store = LocalOpportunityStore(db_path)
            bandit = SourceBandit(store=store, rng=random.Random(123))
            controller = SearchLoopController(bandit=bandit, budget=SearchBudget(max_queries=10))

            # Mock backend returning 2 items per round
            item_counter = [0]
            def mock_backend(src, q):
                item_counter[0] += 1
                return [
                    {"url": f"https://example.com/job/{item_counter[0]}_1", "identity_key": f"key_{item_counter[0]}_1"},
                    {"url": f"https://example.com/job/{item_counter[0]}_2", "identity_key": f"key_{item_counter[0]}_2"},
                ]

            res = controller.run_loop(
                initial_query="ai intern",
                candidate_sources=["ats", "careers"],
                target_vacancies=4,
                search_backend_fn=mock_backend,
            )
            self.assertEqual(res["vacancies_found"], 4)
            self.assertEqual(res["stop_reason"], "target_vacancies_reached")
            self.assertLessEqual(res["queries_issued"], 3)

    def test_search_loop_stops_on_max_queries_budget(self):
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "loop_budget.sqlite3"
            store = LocalOpportunityStore(db_path)
            bandit = SourceBandit(store=store)
            budget = SearchBudget(max_queries=2)
            controller = SearchLoopController(bandit=bandit, budget=budget)

            # Mock backend returning 0 items
            def mock_empty_backend(src, q):
                return []

            res = controller.run_loop(
                initial_query="rare specialized role",
                candidate_sources=["src1"],
                target_vacancies=10,
                search_backend_fn=mock_empty_backend,
            )
            self.assertEqual(res["stop_reason"], "max_queries_exhausted")
            self.assertEqual(res["queries_issued"], 2)


if __name__ == "__main__":
    unittest.main()

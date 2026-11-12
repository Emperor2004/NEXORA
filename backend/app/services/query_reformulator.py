"""Deterministic Query Reformulator.

Generates targeted query variants using domain synonyms, location alternatives,
and role phrasing. Strictly guarantees no query repetition within a run.
"""

import re
from typing import List, Set

_SYNONYMS = {
    "ai": ["machine learning", "artificial intelligence", "deep learning"],
    "machine learning": ["ai", "deep learning", "data science"],
    "intern": ["internship", "research intern", "fellow", "summer intern"],
    "internship": ["intern", "trainee", "student researcher"],
}

_LOCATIONS = ["India", "Bengaluru", "Hyderabad", "Remote", "Pune", "Delhi NCR"]


class QueryReformulator:
    def __init__(self):
        self._issued_queries: Set[str] = set()

    def record_query(self, query: str):
        self._issued_queries.add(self._norm(query))

    def _norm(self, q: str) -> str:
        return re.sub(r"\s+", " ", q.strip().lower())

    def reformulate(self, base_query: str, max_variants: int = 3) -> List[str]:
        variants = []
        norm_base = self._norm(base_query)
        self._issued_queries.add(norm_base)

        words = norm_base.split()
        # Strategy 1: Synonym replacement
        for word, syns in _SYNONYMS.items():
            if word in norm_base:
                for syn in syns:
                    cand = self._norm(re.sub(r"\b" + re.escape(word) + r"\b", syn, norm_base))
                    if cand not in self._issued_queries and cand not in variants:
                        variants.append(cand)
                        self._issued_queries.add(cand)
                        if len(variants) >= max_variants:
                            return variants

        # Strategy 2: Location suffix expansion
        for loc in _LOCATIONS:
            cand = self._norm(f"{norm_base} {loc}")
            if cand not in self._issued_queries and cand not in variants:
                variants.append(cand)
                self._issued_queries.add(cand)
                if len(variants) >= max_variants:
                    return variants

        return variants

"""Local offline text embedding similarity stub.

Uses TF-IDF + cosine similarity over opportunity text and candidate profile
to provide deterministic local similarity scores without external network dependencies.
"""

import math
import re
from typing import Dict, List, Set


def _tokenize(text: str) -> List[str]:
    return [t for t in re.findall(r"\b[a-zA-Z0-9_]{2,}\b", text.lower()) if not t.isdigit()]


def _term_freq(tokens: List[str]) -> Dict[str, float]:
    freq: Dict[str, float] = {}
    for t in tokens:
        freq[t] = freq.get(t, 0.0) + 1.0
    total = len(tokens) or 1
    return {k: v / total for k, v in freq.items()}


def compute_role_similarity(text_a: str, text_b: str) -> float:
    """Computes cosine similarity between two text snippets deterministically."""
    if not text_a or not text_b:
        return 0.0
    tokens_a = _tokenize(text_a)
    tokens_b = _tokenize(text_b)
    if not tokens_a or not tokens_b:
        return 0.0

    tf_a = _term_freq(tokens_a)
    tf_b = _term_freq(tokens_b)

    all_vocab: Set[str] = set(tf_a.keys()).union(set(tf_b.keys()))

    dot_product = sum(tf_a.get(term, 0.0) * tf_b.get(term, 0.0) for term in all_vocab)
    norm_a = math.sqrt(sum(v * v for v in tf_a.values()))
    norm_b = math.sqrt(sum(v * v for v in tf_b.values()))

    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    sim = dot_product / (norm_a * norm_b)
    return max(0.0, min(1.0, sim))


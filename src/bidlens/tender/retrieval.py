"""Three ways to find the clauses that hold a rule.

bm25    keyword search
hybrid  keyword search and embeddings, merged by rank
whole   no search: the whole tender goes to the AI
"""

import math
import re

from rank_bm25 import BM25Okapi

from bidlens.ai import AIProvider

from .clauses import Clause

METHODS = ("bm25", "hybrid", "whole")
TOP_K = 4

# One question per rule, in everyday procurement words.
QUERIES = {
    "bid_number": "bid number",
    "item": "item goods required",
    "quantity": "total quantity",
    "min_avg_turnover_inr": "bidder minimum average annual turnover last three "
    "financial years",
    "mse_exempt": "Micro and Small Enterprises MSE exemption from turnover condition",
    "startup_exempt": "startups exemption from turnover condition",
    "required_docs": "documents to upload with offer GST certificate PAN card turnover "
    "certificate Udyam",
    "check_debarment": "bidder debarred blacklisted banned not eligible",
}


def _words(text: str) -> list[str]:
    """Lower case, with a plural "s" dropped so "startups" finds "startup"."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words]


def _bm25_order(clauses: list[Clause], query: str) -> list[int]:
    index = BM25Okapi([_words(c.text) for c in clauses])
    scores = index.get_scores(_words(query))
    return sorted(range(len(clauses)), key=lambda i: -scores[i])


def _cosine(a: list[float], b: list[float]) -> float:
    size = math.hypot(*a) * math.hypot(*b)
    return sum(x * y for x, y in zip(a, b, strict=True)) / size if size else 0.0


def _merge(orders: list[list[int]]) -> list[int]:
    """Reciprocal rank fusion: a clause scores 1/(60 + rank) in each list."""
    scores: dict[int, float] = {}
    for order in orders:
        for rank, index in enumerate(order, start=1):
            scores[index] = scores.get(index, 0.0) + 1 / (60 + rank)
    return sorted(scores, key=lambda i: -scores[i])


def find_clauses(
    clauses: list[Clause], method: str, provider: AIProvider | None = None
) -> dict[str, list[Clause]]:
    """For each rule, the clauses that would be shown to the AI."""
    if method == "whole":
        return {rule: clauses for rule in QUERIES}
    orders = {rule: [_bm25_order(clauses, q)] for rule, q in QUERIES.items()}
    if method == "hybrid":
        if provider is None:
            raise ValueError("hybrid search needs an AI provider for embeddings")
        vectors = provider.embed([c.text for c in clauses] + list(QUERIES.values()))
        documents, questions = vectors[: len(clauses)], vectors[len(clauses) :]
        for rule, question in zip(QUERIES, questions, strict=True):
            near = [_cosine(question, document) for document in documents]
            orders[rule].append(sorted(range(len(near)), key=lambda i: -near[i]))
    return {
        rule: [clauses[i] for i in _merge(lists)[:TOP_K]]
        for rule, lists in orders.items()
    }

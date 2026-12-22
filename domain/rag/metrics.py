"""RAG 检索评测指标（纯函数，无外部依赖）。"""

import math


def recall_at_k(ranked: list, relevant: set, k: int = 5) -> float:
    if not relevant:
        return 0.0
    return len(set(ranked[:k]) & relevant) / len(relevant)


def mrr_at_k(ranked: list, relevant: set, k: int = 10) -> float:
    for rank, tour_id in enumerate(ranked[:k], start=1):
        if tour_id in relevant:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(ranked: list, relevant: set, k: int = 5) -> float:
    dcg = sum(
        1.0 / math.log2(rank + 1)
        for rank, tour_id in enumerate(ranked[:k], start=1)
        if tour_id in relevant
    )
    ideal_hits = min(len(relevant), k)
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
    return dcg / idcg if idcg else 0.0
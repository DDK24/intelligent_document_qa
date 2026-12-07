from typing import Hashable


def rrf_fuse(rankings: list[list[Hashable]], k: int = 60) -> list[tuple[Hashable, float]]:
    """Reciprocal Rank Fusion：score(d) = Σ 1/(k + rank_i(d))，rank 从 1 开始。

    只依赖名次，不要求各路检索的分数可比（向量相似度与全文检索分数量纲不同）。
    """
    scores: dict[Hashable, float] = {}
    for ranking in rankings:
        for rank, key in enumerate(ranking, start=1):
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: item[1], reverse=True)

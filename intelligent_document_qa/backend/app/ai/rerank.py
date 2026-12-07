"""可选的重排序（P2）。默认关闭；cross_encoder 需要 pip install sentence-transformers。"""
from functools import lru_cache

from app.core.config import settings


class RerankError(Exception):
    pass


class CrossEncoderReranker:
    def __init__(self, model: str):
        try:
            from sentence_transformers import CrossEncoder
        except ImportError as exc:
            raise RerankError("未安装 sentence-transformers，无法启用重排序（pip install sentence-transformers）") from exc
        self._model = CrossEncoder(model)

    def scores(self, query: str, texts: list[str]) -> list[float]:
        return [float(s) for s in self._model.predict([(query, t) for t in texts])]


@lru_cache(maxsize=1)
def get_reranker() -> CrossEncoderReranker | None:
    if settings.reranker.lower() == "cross_encoder":
        return CrossEncoderReranker(settings.reranker_model)
    return None

"""向量化提供方。业务代码只依赖 EmbeddingProvider 接口。"""
import hashlib
import math
import re
from abc import ABC, abstractmethod
from functools import lru_cache

import httpx

from app.core.config import settings


class EmbeddingError(Exception):
    """向量化失败，message 面向用户展示。"""


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    return [x / norm for x in vec] if norm > 0 else vec


class EmbeddingProvider(ABC):
    name = "base"

    def __init__(self, model: str, dim: int, batch_size: int = 16):
        self.model = model
        self.dim = dim
        self.batch_size = max(1, batch_size)

    @abstractmethod
    def _embed_batch(self, texts: list[str]) -> list[list[float]]: ...

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        result: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start:start + self.batch_size]
            vectors = self._embed_batch(batch)
            if len(vectors) != len(batch):
                raise EmbeddingError(f"向量化服务返回数量异常：期望 {len(batch)}，实际 {len(vectors)}")
            result.extend(_normalize(v) for v in vectors)
        self._check_dim(result)
        return result

    def embed_query(self, text: str) -> list[float]:
        vector = _normalize(self._embed_batch([self.query_prefix + text])[0])
        self._check_dim([vector])
        return vector

    query_prefix = ""

    def _check_dim(self, vectors: list[list[float]]) -> None:
        for v in vectors:
            if len(v) != self.dim:
                raise EmbeddingError(
                    f"模型 {self.model} 输出 {len(v)} 维向量，但配置 EMBEDDING_DIM={self.dim}，"
                    "且数据库列维度由该值决定。请修改 .env 使其一致；更换维度需要重建向量列并重新索引"
                    "（见 README“更换 Embedding 模型”）。"
                )


class HashEmbedding(EmbeddingProvider):
    """无需任何模型的确定性哈希词袋向量。仅用于离线演示与自动化测试，语义能力有限。"""

    name = "hash"
    _TOKEN = re.compile(r"[\u4e00-\u9fff]+|[A-Za-z0-9]+")

    def _features(self, text: str) -> list[str]:
        feats: list[str] = []
        for run in self._TOKEN.findall(text.lower()):
            if "\u4e00" <= run[0] <= "\u9fff":
                feats.extend(run)  # 单字
                feats.extend(run[i:i + 2] for i in range(len(run) - 1))  # 二元组
            else:
                feats.append(run)
        return feats

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dim
            for feat in self._features(text):
                digest = hashlib.md5(feat.encode("utf-8")).digest()
                index = int.from_bytes(digest[:4], "little") % self.dim
                sign = 1.0 if digest[4] & 1 else -1.0
                vec[index] += sign
            out.append([math.copysign(math.sqrt(abs(x)), x) if x else 0.0 for x in vec])
        return out


class OllamaEmbedding(EmbeddingProvider):
    name = "ollama"

    def __init__(self, model: str, dim: int, base_url: str, batch_size: int = 16,
                 timeout: float = 180.0, client=None):
        super().__init__(model, dim, batch_size)
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._http = client or httpx  # 可注入假客户端，便于不联网测试

    def _post(self, path: str, payload: dict):
        try:
            return self._http.post(f"{self.base_url}{path}", json=payload, timeout=self.timeout)
        except httpx.ConnectError as exc:
            raise EmbeddingError(
                f"无法连接 Ollama（{self.base_url}）。请确认 Ollama 已启动，并已执行：ollama pull {self.model}"
            ) from exc
        except httpx.TimeoutException as exc:
            raise EmbeddingError("Ollama 向量化超时（首次调用需要加载模型，可稍后重试）") from exc

    @staticmethod
    def _json_error(resp) -> str | None:
        """仅当响应体是 JSON 且带 error 字段时返回错误文本；旧版 Ollama 的 404 是纯文本。"""
        try:
            value = resp.json().get("error")
        except Exception:  # noqa: BLE001
            return None
        return str(value)[:300] if value else None

    @classmethod
    def _error_text(cls, resp) -> str:
        return cls._json_error(resp) or str(resp.text)[:300]

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        resp = self._post("/api/embed", {"model": self.model, "input": texts})
        if resp.status_code == 200:
            return resp.json()["embeddings"]
        detail = self._error_text(resp)
        json_error = (self._json_error(resp) or "").lower()
        if resp.status_code == 404 and "model" in json_error and "not found" in json_error:
            raise EmbeddingError(f"Ollama 中没有模型 {self.model}，请先执行：ollama pull {self.model}")
        if resp.status_code == 404:  # 旧版 Ollama 没有 /api/embed，回退到逐条接口
            vectors = []
            for text in texts:
                r = self._post("/api/embeddings", {"model": self.model, "prompt": text})
                if r.status_code != 200:
                    raise EmbeddingError(f"Ollama 向量化失败（HTTP {r.status_code}）：{self._error_text(r)}")
                vectors.append(r.json()["embedding"])
            return vectors
        raise EmbeddingError(f"Ollama 向量化失败（HTTP {resp.status_code}）：{detail}")


class OpenAIEmbedding(EmbeddingProvider):
    name = "openai"

    def __init__(self, model: str, dim: int, base_url: str, api_key: str | None,
                 batch_size: int = 16, timeout: float = 120.0, client=None, truncate: bool = False):
        super().__init__(model, dim, batch_size)
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._http = client or httpx
        self.truncate = truncate

    def _fit(self, vectors: list[list[float]]) -> list[list[float]]:
        """模型输出维度大于目标维度时，截断并重新归一化（火山官方给出的降维做法）。"""
        if not self.truncate:
            return vectors
        return [_normalize(v[:self.dim]) if len(v) > self.dim else v for v in vectors]

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        try:
            resp = self._http.post(
                f"{self.base_url}/embeddings",
                json={"model": self.model, "input": texts},
                headers=headers,
                timeout=self.timeout,
            )
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"无法连接向量化服务（{self.base_url}）：{type(exc).__name__}") from exc
        if resp.status_code != 200:
            raise EmbeddingError(f"向量化服务返回 HTTP {resp.status_code}：{resp.text[:300]}")
        data = sorted(resp.json()["data"], key=lambda item: item["index"])
        return self._fit([item["embedding"] for item in data])


class SentenceTransformerEmbedding(EmbeddingProvider):
    """本地 sentence-transformers（需额外安装 sentence-transformers 与 torch）。"""

    name = "sentence_transformers"

    def __init__(self, model: str, dim: int, batch_size: int = 16):
        super().__init__(model, dim, batch_size)
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise EmbeddingError(
                "未安装 sentence-transformers。请执行：pip install sentence-transformers，"
                "或改用 EMBEDDING_PROVIDER=ollama"
            ) from exc
        self._model = SentenceTransformer(model)
        lowered = model.lower()
        if "bge" in lowered and "zh" in lowered:
            self.query_prefix = "为这个句子生成表示以用于检索相关文章："

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        return self._model.encode(texts, normalize_embeddings=True, batch_size=self.batch_size).tolist()


def _active_config_key() -> str | None:
    """回退方案：复用「模型设置」页面已保存并启用的 API Key。

    Embedding 只能通过 .env 配置，但 .env 里留空时没必要让用户再抄一份密钥。
    这里读取数据库中启用中的模型配置，与对话模型共用同一个密钥。
    服务启动时读取一次（get_embedding_provider 有缓存），修改 Key 后需重启后端。
    """
    try:
        from sqlalchemy import select

        from app.core.crypto import decrypt_secret
        from app.db import SessionLocal
        from app.models.system import ModelConfig

        with SessionLocal() as db:
            cfg = db.scalar(select(ModelConfig).where(ModelConfig.is_active.is_(True)))
            return decrypt_secret(cfg.api_key_encrypted) if cfg is not None else None
    except Exception:  # noqa: BLE001  数据库不可用时不阻塞，交由调用方报错
        return None


def build_embedding_provider() -> EmbeddingProvider:
    provider = settings.embedding_provider.lower()
    model, dim, batch = settings.embedding_model, settings.embedding_dim, settings.embedding_batch_size
    if provider == "hash":
        return HashEmbedding(model or "hash", dim, batch)
    if provider == "ollama":
        return OllamaEmbedding(model, dim, settings.ollama_base_url, batch)
    if provider == "openai":
        base = settings.embedding_base_url or settings.openai_base_url
        if not base:
            raise EmbeddingError("EMBEDDING_PROVIDER=openai 需要设置 EMBEDDING_BASE_URL 或 OPENAI_BASE_URL")
        key = settings.embedding_api_key or settings.openai_api_key or _active_config_key()
        return OpenAIEmbedding(model, dim, base, key, batch, truncate=settings.embedding_truncate)
    if provider in ("sentence_transformers", "sentence-transformers", "local"):
        return SentenceTransformerEmbedding(model, dim, batch)
    raise EmbeddingError(f"未知的 EMBEDDING_PROVIDER：{settings.embedding_provider}")


@lru_cache(maxsize=1)
def get_embedding_provider() -> EmbeddingProvider:
    return build_embedding_provider()


def reset_embedding_provider() -> None:
    get_embedding_provider.cache_clear()

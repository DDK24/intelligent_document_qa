from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.llm.base import LLMError, LLMProvider
from app.ai.llm.fake import FakeProvider
from app.ai.llm.ollama import OllamaProvider
from app.ai.llm.openai_compat import OpenAICompatibleProvider
from app.core.config import settings
from app.core.crypto import decrypt_secret
from app.models.system import ModelConfig

PROVIDERS = ("openai", "ollama", "fake")


def build_provider(provider: str, base_url: str | None, api_key: str | None, model: str | None) -> LLMProvider:
    provider = (provider or "").lower()
    timeout = settings.llm_timeout_seconds
    if provider == "openai":
        if not base_url or not model:
            raise LLMError("在线模型需要配置服务地址（base_url）和模型名称")
        return OpenAICompatibleProvider(base_url, api_key, model, timeout)
    if provider == "ollama":
        if not model:
            raise LLMError("Ollama 需要配置模型名称")
        return OllamaProvider(base_url or settings.ollama_base_url, model, max(timeout, 300.0))
    if provider == "fake":
        return FakeProvider(model or "extractive-demo")
    raise LLMError(f"未知的模型提供方：{provider}")


def provider_from_config(cfg: ModelConfig) -> LLMProvider:
    api_key = decrypt_secret(cfg.api_key_encrypted)
    if cfg.provider == "openai" and cfg.api_key_encrypted and api_key is None:
        raise LLMError("已保存的 API Key 无法解密（SECRET_KEY 可能已更换），请在模型设置中重新填写")
    return build_provider(cfg.provider, cfg.base_url, api_key, cfg.model_name)


def provider_from_env() -> LLMProvider:
    if settings.llm_provider.lower() == "openai":
        return build_provider("openai", settings.openai_base_url, settings.openai_api_key, settings.openai_model)
    if settings.llm_provider.lower() == "ollama":
        return build_provider("ollama", settings.ollama_base_url, None, settings.ollama_model)
    return build_provider(settings.llm_provider, None, None, None)


def get_active_config(db: Session) -> ModelConfig | None:
    return db.scalar(select(ModelConfig).where(ModelConfig.is_active.is_(True)))


def resolve_provider(db: Session) -> tuple[LLMProvider, float, int | None]:
    """返回 (provider, temperature, max_tokens)。数据库中的启用配置优先，否则用 .env。"""
    cfg = get_active_config(db)
    if cfg is not None:
        return provider_from_config(cfg), cfg.temperature, cfg.max_tokens
    return provider_from_env(), settings.llm_temperature, None

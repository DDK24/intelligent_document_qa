import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingError, get_embedding_provider
from app.ai.llm.base import LLMError
from app.ai.llm.factory import get_active_config, provider_from_config, provider_from_env
from app.api.deps import get_current_user, require_admin
from app.core.config import settings
from app.core.crypto import decrypt_secret, encrypt_secret, mask_secret
from app.db import get_db
from app.models.system import ModelConfig
from app.models.user import User
from app.schemas.chat import ModelConfigIn, ModelConfigOut
from app.services.audit import log_action

router = APIRouter(prefix="/api/models", tags=["models"])


def _out(cfg: ModelConfig) -> ModelConfigOut:
    key = decrypt_secret(cfg.api_key_encrypted)
    return ModelConfigOut(
        id=cfg.id, name=cfg.name, provider=cfg.provider, base_url=cfg.base_url, model_name=cfg.model_name,
        has_api_key=bool(cfg.api_key_encrypted), api_key_masked=mask_secret(key),
        temperature=cfg.temperature, max_tokens=cfg.max_tokens, is_active=cfg.is_active,
    )


def _check(payload: ModelConfigIn) -> None:
    if payload.provider == "openai" and not payload.base_url:
        raise HTTPException(status_code=422, detail="在线模型必须填写服务地址（如 https://api.openai.com/v1）")


def _get(db: Session, cfg_id: uuid.UUID) -> ModelConfig:
    cfg = db.get(ModelConfig, cfg_id)
    if cfg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="模型配置不存在")
    return cfg


@router.get("/active")
def active_model(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """当前生效的模型（所有登录用户可见，不含地址与密钥）。"""
    cfg = get_active_config(db)
    if cfg is not None:
        return {"source": "database", "name": cfg.name, "provider": cfg.provider, "model": cfg.model_name}
    return {"source": "environment", "name": "环境变量默认配置", "provider": settings.llm_provider,
            "model": {"openai": settings.openai_model, "ollama": settings.ollama_model}.get(settings.llm_provider)}


@router.get("/embedding")
def embedding_info(_: User = Depends(get_current_user)):
    return {"provider": settings.embedding_provider, "model": settings.embedding_model,
            "dim": settings.embedding_dim, "editable": False,
            "note": "Embedding 配置通过 .env 修改（会影响数据库向量维度），修改后需重新索引。"}


@router.post("/embedding/test")
def embedding_test(_: User = Depends(require_admin)):
    started = time.perf_counter()
    try:
        vec = get_embedding_provider().embed_query("连接测试")
    except EmbeddingError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "dim": len(vec), "latency_ms": int((time.perf_counter() - started) * 1000)}


@router.get("", response_model=list[ModelConfigOut])
def list_configs(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [_out(c) for c in db.scalars(select(ModelConfig).order_by(ModelConfig.created_at))]


@router.post("", response_model=ModelConfigOut, status_code=status.HTTP_201_CREATED)
def create_config(payload: ModelConfigIn, request: Request, admin: User = Depends(require_admin),
                  db: Session = Depends(get_db)):
    _check(payload)
    cfg = ModelConfig(
        name=payload.name, provider=payload.provider, base_url=payload.base_url, model_name=payload.model_name,
        api_key_encrypted=encrypt_secret(payload.api_key) if payload.api_key else None,
        temperature=payload.temperature, max_tokens=payload.max_tokens,
    )
    db.add(cfg)
    db.commit()
    db.refresh(cfg)
    log_action(db, "model_create", user=admin, resource_type="model_config", resource_id=str(cfg.id),
               detail={"provider": cfg.provider, "model": cfg.model_name}, request=request)
    return _out(cfg)


@router.put("/{cfg_id}", response_model=ModelConfigOut)
def update_config(cfg_id: uuid.UUID, payload: ModelConfigIn, request: Request,
                  admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    _check(payload)
    cfg = _get(db, cfg_id)
    cfg.name, cfg.provider, cfg.base_url = payload.name, payload.provider, payload.base_url
    cfg.model_name, cfg.temperature, cfg.max_tokens = payload.model_name, payload.temperature, payload.max_tokens
    if payload.api_key is not None:  # None 表示保持原密钥
        cfg.api_key_encrypted = encrypt_secret(payload.api_key) if payload.api_key else None
    db.commit()
    db.refresh(cfg)
    log_action(db, "model_update", user=admin, resource_type="model_config", resource_id=str(cfg.id),
               detail={"provider": cfg.provider, "model": cfg.model_name,
                       "api_key_changed": payload.api_key is not None}, request=request)
    return _out(cfg)


@router.delete("/{cfg_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_config(cfg_id: uuid.UUID, request: Request, admin: User = Depends(require_admin),
                  db: Session = Depends(get_db)):
    cfg = _get(db, cfg_id)
    db.delete(cfg)
    db.commit()
    log_action(db, "model_delete", user=admin, resource_type="model_config", resource_id=str(cfg_id), request=request)


@router.post("/{cfg_id}/activate", response_model=ModelConfigOut)
def activate_config(cfg_id: uuid.UUID, request: Request, admin: User = Depends(require_admin),
                    db: Session = Depends(get_db)):
    cfg = _get(db, cfg_id)
    db.execute(update(ModelConfig).values(is_active=False))
    db.flush()  # 部分唯一索引要求先取消旧的启用项
    cfg.is_active = True
    db.commit()
    db.refresh(cfg)
    log_action(db, "model_activate", user=admin, resource_type="model_config", resource_id=str(cfg.id),
               detail={"provider": cfg.provider, "model": cfg.model_name}, request=request)
    return _out(cfg)


@router.post("/deactivate", status_code=status.HTTP_204_NO_CONTENT)
def deactivate_all(request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """取消所有数据库配置，回退到 .env 默认配置。"""
    db.execute(update(ModelConfig).values(is_active=False))
    db.commit()
    log_action(db, "model_deactivate", user=admin, request=request)


def _run_test(provider) -> dict:
    started = time.perf_counter()
    try:
        reply = provider.chat([{"role": "user", "content": "请只回复两个字：连通"}], temperature=0, max_tokens=32)
    except LLMError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "latency_ms": int((time.perf_counter() - started) * 1000),
            "model": provider.display_name, "reply": reply.strip()[:100]}


@router.post("/test-env")
def test_env(_: User = Depends(require_admin)):
    try:
        return _run_test(provider_from_env())
    except LLMError as exc:
        return {"ok": False, "error": str(exc)}


@router.post("/{cfg_id}/test")
def test_config(cfg_id: uuid.UUID, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    cfg = _get(db, cfg_id)
    try:
        return _run_test(provider_from_config(cfg))
    except LLMError as exc:
        return {"ok": False, "error": str(exc)}

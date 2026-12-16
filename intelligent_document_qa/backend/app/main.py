from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import logging

from app.api import admin, auth, chat, documents, knowledge_bases, models, stats
from app.api.deps import require_admin
from app.core.config import settings
from app.core.ratelimit import RequestLimiter
from app.db import check_database, check_pgvector
from app.models.user import User

# 强制刷新会真实调用向量化与对话模型（计费），按用户限频
_health_refresh_limiter = RequestLimiter(max_requests=3, window_seconds=60)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.validate_for_runtime()
    settings.upload_path.mkdir(parents=True, exist_ok=True)
    if not settings.ingest_inline:
        try:  # 数据库暂不可用时不阻止服务启动，保持 /health 可用
            from app.services.ingestion import recover_stuck_documents

            count = recover_stuck_documents()
            if count:
                logging.getLogger("app").info("已重新提交 %d 个未完成的文档", count)
        except Exception as exc:  # noqa: BLE001
            logging.getLogger("app").warning("启动时恢复文档任务失败：%s", exc)
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.5.0",
    description="智能文档管理与知识问答系统 API",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(knowledge_bases.router)
app.include_router(documents.router)
app.include_router(models.router)
app.include_router(chat.router)
app.include_router(stats.router)
app.include_router(admin.router)


@app.get("/")
def root():
    return {"message": "Intelligent Document QA API", "version": app.version}


@app.get("/health")
def health():
    return {"status": "ok", "service": "backend"}


@app.get("/health/db")
def database_health():
    try:
        check_database()
        return {"status": "ok", "database": "connected", "pgvector": check_pgvector()}
    except Exception as exc:
        # 数据库不可用时返回 503，而不是 200 里塞 error，避免监控把故障当正常
        return JSONResponse(status_code=503, content={"status": "error", "detail": str(exc)})


@app.get("/health/system")
def system_health_endpoint(user: User = Depends(require_admin)):
    """各依赖服务的健康状态（仅管理员可见，不包含任何密钥）。

    GET 是只读的：只返回缓存或本地检查结果，不触发向量化与对话模型的远程调用。
    需要立即重新探测时由前端调用 POST /health/system/refresh。
    """
    from app.services.health import system_health

    return system_health(refresh=False, allow_probe=False)


@app.post("/health/system/refresh")
def system_health_refresh(user: User = Depends(require_admin)):
    """强制重新探测（会真实调用向量化与对话模型，产生费用），按用户限频。"""
    from app.services.health import system_health

    if not _health_refresh_limiter.allow(str(user.id)):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="刷新过于频繁，请稍后再试",
        )
    return system_health(refresh=True, allow_probe=True)

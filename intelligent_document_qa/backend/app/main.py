from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import logging

from app.api import admin, auth, chat, documents, knowledge_bases, models, stats
from app.core.config import settings
from app.db import check_database, check_pgvector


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
        return {"status": "error", "detail": str(exc)}


@app.get("/health/system")
def system_health_endpoint(refresh: bool = False):
    """各依赖服务的健康状态（供设置页「运行状态」展示，不包含任何密钥）。"""
    from app.services.health import system_health

    return system_health(refresh=refresh)

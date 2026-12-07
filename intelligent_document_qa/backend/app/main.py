from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import admin, auth, knowledge_bases
from app.core.config import settings
from app.db import check_database, check_pgvector


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.validate_for_runtime()
    settings.upload_path.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.2.0",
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

"""API 测试夹具：使用独立的 *_test 数据库，绝不触碰开发库。

运行前需要 `docker compose up -d db`。可通过环境变量 TEST_DATABASE_URL 指定其他测试库，
库名必须以 _test 结尾。
"""
import os
import shutil
import tempfile
from pathlib import Path

# ---- 必须在导入 app 之前设置环境变量 ----
TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://app:change_this_password@localhost:5432/intelligent_qa_test",
)
os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="iqa_uploads_")
os.environ["APP_ENV"] = "development"
os.environ["SECRET_KEY"] = "test-secret-key-for-pytest-only-0123456789"
os.environ["LOGIN_MAX_FAILURES"] = "5"
# 测试使用离线哈希向量 + 同步入库，不依赖 Ollama
os.environ["EMBEDDING_PROVIDER"] = "hash"
os.environ["EMBEDDING_DIM"] = "256"
os.environ["EMBEDDING_MODEL"] = "hash"
os.environ["INGEST_INLINE"] = "true"
os.environ["LLM_PROVIDER"] = "fake"  # 问答测试使用摘录式假模型
os.environ["CHUNK_SIZE"] = "200"
os.environ["CHUNK_OVERLAP"] = "30"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _ensure_test_database() -> None:
    url = make_url(TEST_DB_URL)
    assert url.database and url.database.endswith("_test"), "测试库名必须以 _test 结尾，防止误删开发数据"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        # 每次测试会话都重建测试库，保证迁移从零开始执行且向量维度与测试配置一致
        conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session", autouse=True)
def _migrated_database():
    _ensure_test_database()
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(cfg, "head")  # 同时验证迁移脚本可执行
    yield


@pytest.fixture(autouse=True)
def _clean_tables(_migrated_database):
    from app.db import Base, engine
    import app.models  # noqa: F401

    names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {names} RESTART IDENTITY CASCADE"))
    from app.api.auth import login_limiter

    login_limiter.clear()
    yield


@pytest.fixture(autouse=True)
def _clean_uploads(_migrated_database):
    """每个用例开始前清空上传目录。

    否则前序用例留下的文件会让「失败上传不留文件」「删除知识库后目录为空」这类断言误报。
    """
    from app.core.config import settings

    root = settings.upload_path
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True, exist_ok=True)
    yield


def _valid_username(name: str) -> str:
    """注册规则要求用户名 3-32 位，而部分用例沿用了 2 字符用户名（如 c1、u1）。

    统一在夹具里补齐为合法用户名，避免整批用例在第一个断言处就失败；
    直接调用 register() 的用例不受影响（它们要验证的正是非法用户名被拒绝）。
    """
    return name if len(name) >= 3 else f"user_{name}"


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as c:
        yield c


def register(client, username: str, password: str = "Passw0rd123", email: str | None = None):
    body = {"username": username, "password": password}
    if email:
        body["email"] = email
    return client.post("/api/auth/register", json=body)


def login_headers(client, username: str, password: str = "Passw0rd123") -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def make_user(client):
    """创建并登录用户，返回认证头。"""
    def _make(username: str, password: str = "Passw0rd123", email: str | None = None) -> dict:
        username = _valid_username(username)
        r = register(client, username, password, email)
        assert r.status_code == 201, r.text
        return login_headers(client, username, password)
    return _make


@pytest.fixture()
def make_admin(client):
    from sqlalchemy import select
    from app.db import SessionLocal
    from app.models.user import User

    def _make(username: str = "admin", password: str = "Passw0rd123") -> dict:
        username = _valid_username(username)
        r = register(client, username, password)
        assert r.status_code == 201, r.text
        with SessionLocal() as db:
            u = db.scalar(select(User).where(User.username == username))
            u.role = "admin"
            db.commit()
        return login_headers(client, username, password)
    return _make

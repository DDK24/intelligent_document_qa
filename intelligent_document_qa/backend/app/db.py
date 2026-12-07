from typing import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    """所有 ORM 模型的基类，Alembic 通过 Base.metadata 识别表结构。"""


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database() -> bool:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return True


def check_pgvector() -> bool:
    """返回 pgvector 扩展是否已在当前数据库启用。"""
    with engine.connect() as connection:
        row = connection.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).first()
    return row is not None

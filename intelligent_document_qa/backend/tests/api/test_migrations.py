from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from app.db import Base, engine
import app.models  # noqa: F401


def test_tables_exist_and_pgvector_enabled():
    names = set(inspect(engine).get_table_names())
    for expected in ("users", "knowledge_bases", "operation_logs", "alembic_version"):
        assert expected in names
    with engine.connect() as conn:
        row = conn.exec_driver_sql("SELECT 1 FROM pg_extension WHERE extname = 'vector'").first()
    assert row is not None


def test_models_match_migrations_for_tables_and_columns():
    """迁移脚本是手写的，用此测试防止模型与迁移脚本在表/列层面漂移。"""
    with engine.connect() as conn:
        diffs = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    structural = [d for d in diffs if d[0] in ("add_table", "remove_table", "add_column", "remove_column")]
    assert structural == [], structural

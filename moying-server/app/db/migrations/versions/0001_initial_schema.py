"""Create the complete v1.2.2 MVP database baseline."""

from __future__ import annotations

from pathlib import Path

from alembic import op

import app.db.models  # noqa: F401
from app.db.base import Base

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[1] / "sql"


def _execute_frozen_postgresql_sql(filename: str) -> None:
    """执行冻结的 PostgreSQL 基线，避免未来 ORM 改动改变历史迁移。"""
    sql = (SQL_DIR / filename).read_text(encoding="utf-8")
    for statement in sql.split(";\n"):
        if statement.strip():
            op.execute(statement.strip())


def upgrade() -> None:
    """
    初始迁移以当前 ORM 元数据为冻结基线创建全部 §3.5 表。

    后续任何模型变更必须新增迁移，不得回改本文件；这样 ORM、Alembic 与
    PostgreSQL DDL 在初始基线处保持逐字段一致。
    """
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        _execute_frozen_postgresql_sql("0001_upgrade.sql")
        return
    Base.metadata.create_all(bind=bind, checkfirst=False)
    op.execute("INSERT INTO event_cursors(stream_name, last_id) VALUES ('global', 0)")


def downgrade() -> None:
    """按外键依赖顺序回滚全部初始表。"""
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        _execute_frozen_postgresql_sql("0001_downgrade.sql")
        return
    Base.metadata.drop_all(bind=bind, checkfirst=False)

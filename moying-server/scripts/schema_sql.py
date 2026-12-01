"""输出 PostgreSQL 初始基线 SQL，供 CI 或容器内迁移校验。"""

from __future__ import annotations

import argparse

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable, DropTable

import app.db.models  # noqa: F401
from app.db.base import Base


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--drop", action="store_true", help="输出回滚 SQL")
    args = parser.parse_args()
    dialect = postgresql.dialect()
    if args.drop:
        for table in reversed(Base.metadata.sorted_tables):
            print(str(DropTable(table).compile(dialect=dialect)).strip() + " CASCADE;")
        return
    for table in Base.metadata.sorted_tables:
        print(str(CreateTable(table).compile(dialect=dialect)).strip() + ";")
        for index in sorted(table.indexes, key=lambda item: item.name or ""):
            print(str(CreateIndex(index).compile(dialect=dialect)).strip() + ";")
    print("INSERT INTO event_cursors(stream_name, last_id) VALUES ('global', 0);")


if __name__ == "__main__":
    main()

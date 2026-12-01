"""初始迁移在空库上的 upgrade/downgrade 往返。"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from alembic import command
from alembic.config import Config


def test_initial_migration_round_trip_sqlite() -> None:
    from app.core.config import get_settings

    workdir = Path(".tmp")
    workdir.mkdir(exist_ok=True)
    database = workdir / f"migration-{uuid.uuid4()}.db"
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{database.as_posix()}"
    get_settings.cache_clear()
    try:
        config = Config("alembic.ini")
        command.upgrade(config, "head")
        command.downgrade(config, "base")
        command.upgrade(config, "head")
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        get_settings.cache_clear()
        database.unlink(missing_ok=True)

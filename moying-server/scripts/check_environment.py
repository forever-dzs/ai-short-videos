"""检查配置、数据库、Redis 与 MinIO 基础连通性。"""

from __future__ import annotations

import asyncio

from redis.asyncio import Redis
from sqlalchemy import text

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_engine
from app.media.storage import build_storage_service


async def check() -> int:
    configure_logging()
    settings = get_settings()
    failures = 0
    print(f"app_env={settings.app_env}")
    print(f"api_prefix={settings.api_prefix}")
    try:
        async with get_engine().connect() as connection:
            await connection.execute(text("SELECT 1"))
        print("postgres=ok")
    except Exception as exc:
        failures += 1
        print(f"postgres=failed ({type(exc).__name__}: {exc})")
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        await redis.ping()
        print("redis=ok")
    except Exception as exc:
        failures += 1
        print(f"redis=failed ({type(exc).__name__}: {exc})")
    finally:
        await redis.aclose()
    try:
        storage = build_storage_service(settings)
        storage.ensure_bucket()
        print(f"minio=ok bucket={storage.bucket}")
    except Exception as exc:
        failures += 1
        print(f"minio=failed ({type(exc).__name__}: {exc})")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(check()))

"""存活与就绪检查。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import settings_dependency
from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.core.response import ApiResponse, success_response
from app.db.session import get_db
from app.media.storage import StorageService, build_storage_service

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("/live", response_model=ApiResponse[dict])
async def liveness() -> ApiResponse[dict]:
    return success_response({"status": "alive"})


@router.get("/ready", response_model=ApiResponse[dict])
async def readiness(
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[dict]:
    checks: dict[str, str] = {}
    try:
        await session.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as exc:
        raise AppError(
            503,
            ErrorCode.INTERNAL_ERROR,
            "PostgreSQL 不可用",
            details={"postgres": "failed"},
            retryable=True,
        ) from exc
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        await redis.ping()
        checks["redis"] = "ok"
    except Exception as exc:
        raise AppError(
            503,
            ErrorCode.INTERNAL_ERROR,
            "Redis 不可用",
            details={**checks, "redis": "failed"},
            retryable=True,
        ) from exc
    finally:
        await redis.aclose()
    storage: StorageService = build_storage_service(settings)
    try:
        storage.ensure_bucket()
        if not storage.bucket_exists():
            raise RuntimeError("bucket missing")
        checks["minio"] = "ok"
    except Exception as exc:
        raise AppError(
            503,
            ErrorCode.STORAGE_ERROR,
            "MinIO 不可用",
            details={**checks, "minio": "failed"},
            retryable=True,
        ) from exc
    return success_response({"status": "ready", "checks": checks})

"""FastAPI 认证与基础依赖。"""

from __future__ import annotations

import uuid

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError
from app.core.security import decode_access_token
from app.db.models.user import User
from app.db.session import get_db
from app.media.storage import StorageService, build_storage_service
from app.realtime.event_bus import RedisEventBus

_bearer = HTTPBearer(auto_error=False)


def settings_dependency() -> Settings:
    return get_settings()


async def get_event_bus(
    settings: Settings = Depends(settings_dependency),
):
    """请求级 Redis 唤醒通道仅用于提交后通知，不承载业务状态。"""
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    bus = RedisEventBus(redis, settings)
    try:
        yield bus
    finally:
        await bus.close()


def get_storage_service(
    settings: Settings = Depends(settings_dependency),
) -> StorageService:
    return build_storage_service(settings)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: AsyncSession = Depends(get_db),
) -> User:
    """认证依赖只解析身份；资源归属由具体模块继续校验。"""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("缺少 Bearer Access Token")
    payload = decode_access_token(credentials.credentials)
    try:
        user_id = uuid.UUID(str(payload["sub"]))
    except (ValueError, KeyError) as exc:
        raise AuthenticationError("Access Token 用户标识无效") from exc
    user = await session.get(User, user_id)
    if user is None or user.status != "ACTIVE":
        raise AuthenticationError("用户不存在或已停用")
    return user

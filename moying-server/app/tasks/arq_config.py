"""Arq Redis 配置。"""

from arq.connections import RedisSettings

from app.core.config import Settings


def build_redis_settings(settings: Settings) -> RedisSettings:
    return RedisSettings.from_dsn(settings.redis_url)

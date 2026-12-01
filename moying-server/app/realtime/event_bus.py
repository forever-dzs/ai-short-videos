"""Redis Pub/Sub 只负责唤醒，不保存事件事实。"""

from __future__ import annotations

import json

from redis.asyncio import Redis

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class RedisEventBus:
    def __init__(self, redis: Redis, settings: Settings) -> None:
        self.redis = redis
        self.channel = f"{settings.arq_queue_name}:events"

    async def notify(self, user_id: str, event_id: int) -> None:
        """发布失败不应回滚已提交的 PostgreSQL 业务事务。"""
        try:
            await self.redis.publish(
                self.channel,
                json.dumps({"user_id": user_id, "event_id": event_id}),
            )
        except Exception:
            logger.warning("redis_event_notify_failed", user_id=user_id, event_id=event_id)

    async def pubsub(self):
        client = self.redis.pubsub()
        await client.subscribe(self.channel)
        return client

    async def close(self) -> None:
        await self.redis.aclose()

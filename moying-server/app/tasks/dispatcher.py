"""可靠投递 PENDING/漏消费 QUEUED Job。"""

from __future__ import annotations

import asyncio
from datetime import timedelta

from arq.connections import ArqRedis, RedisSettings, create_pool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.constants import JobStatus
from app.core.logging import get_logger
from app.db.session import get_session_factory
from app.modules.jobs.service import JobService
from app.realtime.event_bus import RedisEventBus
from app.utils.datetime import utc_now

logger = get_logger(__name__)


class ArqJobDispatcher:
    """Arq job id 使用稳定 Job UUID，重复投递不会生成重复消费。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.redis: ArqRedis | None = None

    async def connect(self) -> None:
        self.redis = await create_pool(RedisSettings.from_dsn(self.settings.redis_url))

    def _job_id(self, job_id, attempt_no: int) -> str:
        expected_attempt = max(attempt_no, 0) + 1
        return f"{self.settings.arq_queue_name}:job:{job_id}:attempt-{expected_attempt}"

    async def enqueue(self, job_id, attempt_no: int = 0) -> bool:
        if self.redis is None:
            await self.connect()
        assert self.redis is not None
        result = await self.redis.enqueue_job(
            "execute_job",
            str(job_id),
            _job_id=self._job_id(job_id, attempt_no),
            _queue_name=self.settings.arq_queue_name,
        )
        return result is not None

    async def close(self) -> None:
        if self.redis is not None:
            await self.redis.aclose()
            self.redis = None


class Dispatcher:
    def __init__(
        self,
        settings: Settings,
        arq: ArqJobDispatcher,
        event_bus: RedisEventBus | None = None,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self.settings = settings
        self.arq = arq
        self.event_bus = event_bus
        self.session_factory = session_factory or get_session_factory()

    async def dispatch_once(self) -> int:
        now = utc_now()
        queued_before = now - timedelta(seconds=self.settings.job_dispatch_scan_seconds * 2)
        dispatched = 0
        async with self.session_factory() as session:
            service = JobService(session, self.settings, self.event_bus)
            jobs = await service.repository.list_dispatchable(now, queued_before)
            for job in jobs:
                if job.status == JobStatus.PENDING.value:
                    await service.mark_queued(job)
                try:
                    accepted = await self.arq.enqueue(job.id, job.attempt_no)
                except Exception:
                    logger.exception("job_enqueue_failed", job_id=str(job.id))
                    continue
                if accepted:
                    dispatched += 1
        return dispatched

    async def run_forever(self) -> None:
        while True:
            try:
                await self.dispatch_once()
            except Exception:
                logger.exception("dispatcher_cycle_failed")
            await asyncio.sleep(self.settings.job_dispatch_scan_seconds)

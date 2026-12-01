"""Maintenance 周期任务。"""

from __future__ import annotations

import asyncio

from redis.asyncio import Redis
from sqlalchemy import delete

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models.event import SSEEvent
from app.db.models.idempotency import IdempotencyRecord
from app.db.session import get_session_factory
from app.media.storage import build_storage_service
from app.modules.deletions.service import ResourceDeletionService
from app.modules.jobs.service import JobService
from app.modules.provider_tasks.poller import ProviderPoller
from app.modules.replacements.service import ReplacementHistoryService
from app.realtime.event_bus import RedisEventBus
from app.tasks.cleanup import MaintenanceCleanupService
from app.tasks.dispatcher import ArqJobDispatcher, Dispatcher
from app.utils.datetime import utc_now

logger = get_logger(__name__)


class MaintenanceRunner:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def run_once(self) -> dict[str, int]:
        redis = Redis.from_url(self.settings.redis_url, decode_responses=True)
        event_bus = RedisEventBus(redis, self.settings)
        arq = ArqJobDispatcher(self.settings)
        result = {
            "recovered": 0,
            "failed": 0,
            "dispatched": 0,
            "events": 0,
            "idempotency": 0,
            "provider_polled": 0,
            "provider_succeeded": 0,
            "provider_failed": 0,
            "provider_unknown": 0,
            "media_deleted": 0,
            "media_protected": 0,
            "media_pending": 0,
            "deletions_completed": 0,
            "deletions_waiting": 0,
            "replacement_purged": 0,
            "checkpoints": 0,
            "temp_files": 0,
        }
        try:
            dispatcher = Dispatcher(self.settings, arq, event_bus)
            result["dispatched"] = await dispatcher.dispatch_once()
            async with get_session_factory()() as session:
                service = JobService(session, self.settings, event_bus)
                recovery = await service.recover_expired_leases(utc_now())
                result.update(recovery)
            async with get_session_factory()() as session:
                polled = await ProviderPoller(session, self.settings).poll_once()
                result["provider_polled"] = polled["polled"]
                result["provider_succeeded"] = polled["succeeded"]
                result["provider_failed"] = polled["failed"]
                result["provider_unknown"] = polled["unknown"]
            async with get_session_factory()() as session:
                deletions = await ResourceDeletionService(
                    session,
                    self.settings,
                    event_bus,
                ).resume_pending(limit=self.settings.maintenance_batch_size)
                result["deletions_completed"] = deletions["completed"]
                result["deletions_waiting"] = deletions["waiting"]
            async with get_session_factory()() as session:
                replacements = await ReplacementHistoryService(
                    session,
                    self.settings,
                ).purge_expired(limit=self.settings.maintenance_batch_size)
                await session.commit()
                result["replacement_purged"] = replacements["replacement_batches"]
            async with get_session_factory()() as session:
                cleaned = await MaintenanceCleanupService(
                    session,
                    self.settings,
                    build_storage_service(self.settings),
                ).run()
                result.update(cleaned)
            async with get_session_factory()() as session:
                now = utc_now()
                expired_events = await session.execute(
                    delete(SSEEvent).where(SSEEvent.expires_at < now)
                )
                expired_idempotency = await session.execute(
                    delete(IdempotencyRecord).where(IdempotencyRecord.expires_at < now)
                )
                await session.commit()
                result["events"] = int(expired_events.rowcount or 0)
                result["idempotency"] = int(expired_idempotency.rowcount or 0)
        finally:
            await arq.close()
            await event_bus.close()
        return result

    async def run_forever(self) -> None:
        while True:
            try:
                result = await self.run_once()
                logger.info("maintenance_cycle_complete", **result)
            except Exception:
                logger.exception("maintenance_cycle_failed")
            await asyncio.sleep(self.settings.job_dispatch_scan_seconds)

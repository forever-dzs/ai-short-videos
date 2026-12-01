"""批量 Job 取消与重试；逐项独立失败，成功项不被后续失败回滚。"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.modules.jobs.presenters import job_to_out
from app.modules.jobs.schemas import BatchJobItem, BatchJobResult
from app.modules.jobs.service import JobService
from app.realtime.event_bus import RedisEventBus


class JobBatchService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        event_bus: RedisEventBus | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.event_bus = event_bus
        self.service = JobService(session, settings, event_bus)

    async def cancel_in_transaction(
        self,
        *,
        user_id: uuid.UUID,
        job_ids: list[uuid.UUID],
    ) -> tuple[BatchJobResult, list]:
        items: list[BatchJobItem] = []
        events = []
        for job_id in job_ids:
            try:
                async with self.session.begin_nested():
                    job, event = await self.service.request_cancel_in_transaction(job_id, user_id)
                if event is not None:
                    events.append(event)
                items.append(
                    BatchJobItem(
                        job_id=job_id,
                        success=True,
                        job=job_to_out(job),
                        message="取消请求已提交",
                    )
                )
            except Exception as exc:
                items.append(_failure_item(job_id, exc, "取消失败"))
        return BatchJobResult(items=items), events

    async def retry_in_transaction(
        self,
        *,
        user_id: uuid.UUID,
        job_ids: list[uuid.UUID],
    ) -> tuple[BatchJobResult, list]:
        items: list[BatchJobItem] = []
        events = []
        for job_id in job_ids:
            try:
                async with self.session.begin_nested():
                    job, event = await self.service.retry_job_in_transaction(job_id, user_id)
                events.append(event)
                items.append(
                    BatchJobItem(
                        job_id=job_id,
                        success=True,
                        job=job_to_out(job),
                        message="重试任务已创建",
                    )
                )
            except Exception as exc:
                items.append(_failure_item(job_id, exc, "重试失败"))
        return BatchJobResult(items=items), events

    async def notify_after_commit(self, events: list) -> None:
        for event in events:
            if event is not None:
                await self.service.events.notify_after_commit(event)


def _failure_item(job_id: uuid.UUID, exc: Exception, fallback: str) -> BatchJobItem:
    return BatchJobItem(
        job_id=job_id,
        success=False,
        error_code=getattr(exc, "error_code", ErrorCode.RESOURCE_STATE_CONFLICT),
        message=getattr(exc, "message", fallback),
    )

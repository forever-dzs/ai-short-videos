"""ProviderTask 生命周期与 UNKNOWN 对账边界。"""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.constants import ProviderTaskStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError, ResourceNotFound
from app.db.models.job import ProviderTask
from app.utils.datetime import utc_now


class ProviderTaskService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    async def create(
        self,
        *,
        job_id: uuid.UUID,
        provider: str,
        model_name: str,
        request_payload: dict,
    ) -> ProviderTask:
        task = ProviderTask(
            job_id=job_id,
            provider=provider,
            model_name=model_name,
            status=ProviderTaskStatus.CREATED.value,
            request_payload=request_payload,
        )
        self.session.add(task)
        await self.session.flush()
        return task

    async def mark_submitted(
        self,
        task: ProviderTask,
        *,
        provider_task_id: str,
        response_payload: dict,
    ) -> None:
        task.provider_task_id = provider_task_id
        task.response_payload = response_payload
        task.status = ProviderTaskStatus.SUBMITTED.value
        task.submitted_at = utc_now()
        task.next_poll_at = utc_now() + timedelta(
            seconds=self.settings.provider_poll_interval_seconds
        )
        await self.session.flush()

    async def mark_unknown(
        self,
        task: ProviderTask,
        *,
        error_code: str = ErrorCode.PROVIDER_TIMEOUT_UNKNOWN,
        message: str = "供应商任务结果未知，等待对账",
    ) -> None:
        task.status = ProviderTaskStatus.UNKNOWN.value
        task.error_code = error_code
        task.error_message = message
        task.next_poll_at = utc_now() + timedelta(
            seconds=self.settings.provider_unknown_reconcile_seconds
        )
        await self.session.flush()

    async def mark_failed(
        self,
        task: ProviderTask,
        *,
        error_code: str,
        message: str,
    ) -> None:
        task.status = ProviderTaskStatus.FAILED.value
        task.error_code = error_code
        task.error_message = message[:1000]
        task.finished_at = utc_now()
        task.next_poll_at = None
        await self.session.flush()

    async def mark_cancel_requested(self, task: ProviderTask) -> None:
        if task.status in {
            ProviderTaskStatus.SUCCEEDED.value,
            ProviderTaskStatus.FAILED.value,
            ProviderTaskStatus.CANCELLED.value,
        }:
            return
        task.status = ProviderTaskStatus.CANCEL_REQUESTED.value
        task.next_poll_at = None
        await self.session.flush()

    async def due_tasks(self) -> list[ProviderTask]:
        now = utc_now()
        return list(
            (
                await self.session.scalars(
                    select(ProviderTask)
                    .where(
                        ProviderTask.status.in_(
                            [
                                ProviderTaskStatus.SUBMITTED.value,
                                ProviderTaskStatus.RUNNING.value,
                                ProviderTaskStatus.UNKNOWN.value,
                            ]
                        ),
                        ProviderTask.next_poll_at.is_not(None),
                        ProviderTask.next_poll_at <= now,
                    )
                    .order_by(ProviderTask.next_poll_at.asc())
                    .with_for_update(skip_locked=True)
                    .limit(100)
                )
            ).all()
        )

    async def get(self, task_id: uuid.UUID) -> ProviderTask:
        task = await self.session.get(ProviderTask, task_id)
        if task is None:
            raise ResourceNotFound("ProviderTask 不存在")
        return task

    @staticmethod
    def assert_can_submit(task: ProviderTask) -> None:
        if task.status == ProviderTaskStatus.UNKNOWN.value:
            raise AppError(
                409,
                ErrorCode.PROVIDER_TIMEOUT_UNKNOWN,
                "ProviderTask 状态未知，必须先对账，禁止重复提交",
            )

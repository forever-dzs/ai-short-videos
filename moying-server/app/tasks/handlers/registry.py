"""Job 类型到 Handler 的显式注册表。"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import JobStatus
from app.db.models.job import Job
from app.modules.jobs.service import JobService


@dataclass
class WorkerJobContext:
    """Handler 可用的协作式取消、进度和租约能力。"""

    job_id: uuid.UUID
    worker_id: str
    session: AsyncSession
    service: JobService
    attempt_no: int | None = None

    async def check_cancel(self) -> None:
        if await self.service.worker_should_stop(
            self.job_id,
            worker_id=self.worker_id,
            attempt_no=self.attempt_no,
        ):
            raise JobCancelled

    async def progress(self, value: float, stage: str | None = None) -> None:
        await self.service.update_progress(
            self.job_id,
            self.worker_id,
            attempt_no=self.attempt_no,
            progress=value,
            stage=stage,
        )

    async def wait_for_provider(self, reason: str) -> None:
        await self.service.set_waiting(
            self.job_id,
            self.worker_id,
            attempt_no=self.attempt_no,
            status=JobStatus.WAITING_PROVIDER,
            reason=reason,
        )

    async def wait_for_review(self, reason: str) -> None:
        await self.service.set_waiting(
            self.job_id,
            self.worker_id,
            attempt_no=self.attempt_no,
            status=JobStatus.WAITING_REVIEW,
            reason=reason,
        )


class JobCancelled(Exception):
    """Handler 在安全阶段边界确认取消后抛出。"""


class BaseJobHandler(ABC):
    """所有业务 Job Handler 必须实现可重入的 execute。"""

    @abstractmethod
    async def execute(self, job: Job, context: WorkerJobContext) -> dict | None:
        """返回可公开 output_payload；处理阶段需要在内部保证幂等。"""


class HandlerRegistry:
    def __init__(self) -> None:
        self._handlers: dict[str, BaseJobHandler] = {}

    def register(self, job_type: str, handler: BaseJobHandler) -> None:
        key = job_type.strip()
        if not key:
            raise ValueError("job_type 不能为空")
        self._handlers[key] = handler

    def get(self, job_type: str) -> BaseJobHandler | None:
        return self._handlers.get(job_type)

    @property
    def job_types(self) -> tuple[str, ...]:
        return tuple(sorted(self._handlers))

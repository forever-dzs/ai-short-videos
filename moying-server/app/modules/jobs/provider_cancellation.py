"""Job 取消时向仍在运行的 ProviderTask 发出协作式取消请求。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ProviderTaskStatus
from app.db.models.job import ProviderTask


async def request_provider_cancellation(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    requested_at: datetime,
) -> None:
    tasks = list(
        (
            await session.scalars(
                select(ProviderTask).where(
                    ProviderTask.job_id == job_id,
                    ProviderTask.status.in_(
                        [
                            ProviderTaskStatus.CREATED.value,
                            ProviderTaskStatus.SUBMITTED.value,
                            ProviderTaskStatus.RUNNING.value,
                            ProviderTaskStatus.UNKNOWN.value,
                        ]
                    ),
                )
            )
        ).all()
    )
    for task in tasks:
        task.status = ProviderTaskStatus.CANCEL_REQUESTED.value
        task.next_poll_at = requested_at

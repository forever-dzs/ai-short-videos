"""Job 数据访问与数据库行锁。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import JobStatus
from app.db.models.job import Job, JobAttempt


class JobRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, job: Job) -> None:
        self.session.add(job)
        await self.session.flush()

    async def get_for_user(
        self,
        job_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Job | None:
        stmt = select(Job).where(Job.id == job_id, Job.user_id == user_id)
        stmt = stmt.execution_options(populate_existing=True)
        if for_update:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt)

    async def get(
        self,
        job_id: uuid.UUID,
        *,
        for_update: bool = False,
        skip_locked: bool = False,
    ) -> Job | None:
        stmt = select(Job).where(Job.id == job_id).execution_options(populate_existing=True)
        if for_update:
            stmt = stmt.with_for_update(skip_locked=skip_locked)
        return await self.session.scalar(stmt)

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        *,
        status: str | None,
        job_type: str | None,
        project_id: uuid.UUID | None,
        failed_only: bool,
        include_resolved_failures: bool,
        created_from: datetime | None,
        created_to: datetime | None,
        offset: int,
        limit: int,
    ) -> tuple[list[Job], int]:
        filters = [Job.user_id == user_id]
        if status:
            filters.append(Job.status == status)
            if status == JobStatus.FAILED.value and not include_resolved_failures:
                filters.append(Job.retry_resolved_by_job_id.is_(None))
        if job_type:
            filters.append(Job.job_type == job_type)
        if project_id:
            filters.append(Job.project_id == project_id)
        if failed_only:
            filters.append(Job.status == JobStatus.FAILED.value)
            if not include_resolved_failures:
                filters.append(Job.retry_resolved_by_job_id.is_(None))
        if created_from is not None:
            filters.append(Job.created_at >= created_from)
        if created_to is not None:
            filters.append(Job.created_at <= created_to)
        rows = list(
            (
                await self.session.scalars(
                    select(Job)
                    .where(*filters)
                    .order_by(Job.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(select(func.count()).select_from(Job).where(*filters))
        return rows, int(total or 0)

    async def list_attempts(
        self,
        job_id: uuid.UUID,
        *,
        offset: int,
        limit: int,
    ) -> tuple[list[JobAttempt], int]:
        rows = list(
            (
                await self.session.scalars(
                    select(JobAttempt)
                    .where(JobAttempt.job_id == job_id)
                    .order_by(JobAttempt.attempt_no.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(
            select(func.count()).select_from(JobAttempt).where(JobAttempt.job_id == job_id)
        )
        return rows, int(total or 0)

    async def list_dispatchable(self, now: datetime, queued_before: datetime) -> list[Job]:
        return list(
            (
                await self.session.scalars(
                    select(Job)
                    .where(
                        (
                            (Job.status == JobStatus.PENDING.value)
                            | (
                                (Job.status == JobStatus.QUEUED.value)
                                & (Job.updated_at <= queued_before)
                            )
                        )
                    )
                    .order_by(Job.priority.desc(), Job.created_at.asc())
                    .limit(100)
                )
            ).all()
        )

    async def list_expired_leases(self, now: datetime) -> list[Job]:
        return list(
            (
                await self.session.scalars(
                    select(Job)
                    .where(
                        Job.status.in_([JobStatus.RUNNING.value, JobStatus.CANCELLING.value]),
                        Job.lease_expires_at.is_not(None),
                        Job.lease_expires_at < now,
                    )
                    .with_for_update(skip_locked=True)
                    .limit(100)
                )
            ).all()
        )

    async def list_unstarted_cancelling(self) -> list[Job]:
        """从未启动的 QUEUED/PENDING 取消请求无需等待 Worker 确认。"""
        return list(
            (
                await self.session.scalars(
                    select(Job)
                    .where(
                        Job.status == JobStatus.CANCELLING.value,
                        Job.started_at.is_(None),
                        Job.lease_expires_at.is_(None),
                    )
                    .with_for_update(skip_locked=True)
                    .limit(100)
                )
            ).all()
        )

    async def get_attempt(self, job_id: uuid.UUID, attempt_no: int) -> JobAttempt | None:
        return await self.session.scalar(
            select(JobAttempt).where(
                JobAttempt.job_id == job_id,
                JobAttempt.attempt_no == attempt_no,
            )
        )

    async def retry_children(
        self,
        job_ids: list[uuid.UUID],
        user_id: uuid.UUID,
    ) -> dict[uuid.UUID, uuid.UUID]:
        if not job_ids:
            return {}
        rows = (
            await self.session.execute(
                select(Job.parent_job_id, Job.id)
                .where(
                    Job.parent_job_id.in_(job_ids),
                    Job.user_id == user_id,
                )
                .order_by(Job.created_at.desc())
            )
        ).all()
        children: dict[uuid.UUID, uuid.UUID] = {}
        for parent_job_id, child_job_id in rows:
            if parent_job_id is not None:
                children.setdefault(parent_job_id, child_job_id)
        return children

    async def commit(self) -> None:
        await self.session.commit()

"""Job 状态机、租约、取消、重试与统计。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.constants import (
    TERMINAL_JOB_STATUSES,
    JobAttemptStatus,
    JobStatus,
)
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError, InvalidStateTransition, ResourceNotFound
from app.core.permissions import get_owned_project_or_404
from app.db.models.episode import Episode
from app.db.models.job import Job, JobAttempt
from app.db.models.project import Project
from app.db.models.script import Script
from app.modules.jobs.event_payload import job_event_payload
from app.modules.jobs.lease_recovery import recover_expired_leases
from app.modules.jobs.presenters import job_to_out
from app.modules.jobs.provider_cancellation import request_provider_cancellation
from app.modules.jobs.repository import JobRepository
from app.modules.jobs.retry_policy import ensure_retryable
from app.modules.jobs.schemas import (
    JobAttemptOut,
    JobOut,
    JobStatsOut,
)
from app.modules.jobs.state_machine import transition_job
from app.modules.jobs.stats import load_job_stats
from app.realtime.event_bus import RedisEventBus
from app.realtime.event_service import EventService
from app.utils.datetime import utc_now


class JobService:
    """业务任务状态的唯一写入口。"""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        event_bus: RedisEventBus | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.repository = JobRepository(session)
        self.events = EventService(session, settings, event_bus)

    @staticmethod
    def _claim_matches(
        job: Job,
        worker_id: str | None,
        attempt_no: int | None,
    ) -> bool:
        if worker_id is not None and job.worker_id != worker_id:
            return False
        return attempt_no is None or job.attempt_no == attempt_no

    async def create_job(
        self,
        *,
        user_id: uuid.UUID,
        job_type: str,
        input_payload: dict,
        project_id: uuid.UUID | None = None,
        parent_job_id: uuid.UUID | None = None,
        priority: int = 0,
        max_attempts: int = 3,
        queue_name: str | None = None,
    ) -> Job:
        job, event = await self.create_job_in_transaction(
            user_id=user_id,
            job_type=job_type,
            input_payload=input_payload,
            project_id=project_id,
            parent_job_id=parent_job_id,
            priority=priority,
            max_attempts=max_attempts,
            queue_name=queue_name,
        )
        await self.repository.commit()
        await self.events.notify_after_commit(event)
        return job

    async def create_job_in_transaction(
        self,
        *,
        user_id: uuid.UUID,
        job_type: str,
        input_payload: dict,
        project_id: uuid.UUID | None = None,
        parent_job_id: uuid.UUID | None = None,
        priority: int = 0,
        max_attempts: int = 3,
        queue_name: str | None = None,
    ):
        """供幂等 Router 将 Job、业务快照和幂等记录放进同一事务。"""
        if not job_type.strip():
            raise AppError(422, ErrorCode.VALIDATION_ERROR, "job_type 不能为空")
        if max_attempts < 1:
            raise AppError(422, ErrorCode.VALIDATION_ERROR, "max_attempts 必须大于 0")
        if project_id is not None:
            await get_owned_project_or_404(self.session, user_id, project_id)
        if parent_job_id is not None:
            parent = await self.repository.get_for_user(parent_job_id, user_id)
            if parent is None:
                raise ResourceNotFound("父任务不存在")
        job = Job(
            user_id=user_id,
            project_id=project_id,
            parent_job_id=parent_job_id,
            job_type=job_type.strip(),
            status=JobStatus.PENDING.value,
            input_payload=input_payload,
            priority=priority,
            max_attempts=max_attempts,
            queue_name=queue_name or self.settings.arq_queue_name,
        )
        await self.repository.add(job)
        event = await self.events.stage_event(
            user_id=user_id,
            project_id=project_id,
            job_id=job.id,
            event_type="job.created",
            payload=job_event_payload(job),
        )
        return job, event

    async def get(self, job_id: uuid.UUID, user_id: uuid.UUID) -> Job:
        job = await self.repository.get_for_user(job_id, user_id)
        if job is None:
            raise ResourceNotFound("任务不存在")
        return job

    async def get_out(self, job_id: uuid.UUID, user_id: uuid.UUID) -> JobOut:
        job = await self.get(job_id, user_id)
        children = await self.repository.retry_children([job.id], user_id)
        child_id = children.get(job.id)
        return job_to_out(
            job,
            has_retry_child=child_id is not None,
            retry_child_job_id=child_id,
        )

    async def list(
        self,
        user_id: uuid.UUID,
        *,
        status: str | None,
        job_type: str | None,
        project_id: uuid.UUID | None,
        offset: int,
        limit: int,
        failed_only: bool = False,
        include_resolved_failures: bool = False,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
    ) -> tuple[list[JobOut], int]:
        if created_from is not None and created_to is not None and created_from > created_to:
            raise AppError(
                422,
                ErrorCode.VALIDATION_ERROR,
                "created_from 不能晚于 created_to",
            )
        rows, total = await self.repository.list_for_user(
            user_id,
            status=status,
            job_type=job_type,
            project_id=project_id,
            failed_only=failed_only,
            include_resolved_failures=include_resolved_failures,
            created_from=created_from,
            created_to=created_to,
            offset=offset,
            limit=limit,
        )
        children = await self.repository.retry_children(
            [job.id for job in rows],
            user_id,
        )
        items = [
            job_to_out(
                job,
                has_retry_child=job.id in children,
                retry_child_job_id=children.get(job.id),
            )
            for job in rows
        ]
        return items, total

    async def list_attempts(
        self,
        job_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        offset: int,
        limit: int,
    ) -> tuple[list[JobAttemptOut], int]:
        await self.get(job_id, user_id)
        rows, total = await self.repository.list_attempts(
            job_id,
            offset=offset,
            limit=limit,
        )
        return [JobAttemptOut.model_validate(row) for row in rows], total

    async def list_active_downstream_for_script(
        self,
        *,
        user_id: uuid.UUID,
        script_id: uuid.UUID,
    ) -> list[JobOut]:
        script = await self.session.scalar(
            select(Script.id)
            .join(Project, Project.id == Script.project_id)
            .where(
                Script.id == script_id,
                Script.deleted_at.is_(None),
                Project.user_id == user_id,
                Project.deleted_at.is_(None),
            )
        )
        if script is None:
            raise ResourceNotFound("剧本不存在")
        episode_ids = list(
            (
                await self.session.scalars(
                    select(Episode.id).where(
                        Episode.script_id == script_id,
                        Episode.deleted_at.is_(None),
                    )
                )
            ).all()
        )
        return await self._active_downstream(
            user_id=user_id,
            episode_ids=episode_ids,
            script_id=script_id,
        )

    async def list_active_downstream_for_episode(
        self,
        *,
        user_id: uuid.UUID,
        episode_id: uuid.UUID,
    ) -> list[JobOut]:
        episode = await self.session.scalar(
            select(Episode.id)
            .join(Project, Project.id == Episode.project_id)
            .where(
                Episode.id == episode_id,
                Episode.deleted_at.is_(None),
                Project.user_id == user_id,
                Project.deleted_at.is_(None),
            )
        )
        if episode is None:
            raise ResourceNotFound("剧集不存在")
        return await self._active_downstream(user_id=user_id, episode_ids=[episode_id])

    async def list_active_for_project(
        self,
        *,
        user_id: uuid.UUID,
        project_id: uuid.UUID,
    ) -> list[JobOut]:
        await get_owned_project_or_404(self.session, user_id, project_id)
        rows = list(
            (
                await self.session.scalars(
                    select(Job)
                    .where(
                        Job.user_id == user_id,
                        Job.project_id == project_id,
                        Job.status.notin_(TERMINAL_JOB_STATUSES),
                    )
                    .order_by(Job.created_at.asc())
                )
            ).all()
        )
        return [job_to_out(row) for row in rows]

    async def _active_downstream(
        self,
        *,
        user_id: uuid.UUID,
        episode_ids: list[uuid.UUID],
        script_id: uuid.UUID | None = None,
    ) -> list[JobOut]:
        from app.modules.scripts.downstream import active_downstream_jobs

        rows = await active_downstream_jobs(
            self.session,
            user_id=user_id,
            episode_ids=episode_ids,
            script_id=script_id,
        )
        return [job_to_out(row) for row in rows]

    async def mark_queued(self, job: Job) -> None:
        if JobStatus(job.status) is JobStatus.QUEUED:
            return
        self._transition(job, JobStatus.QUEUED)
        event = await self.events.stage_event(
            user_id=job.user_id,
            project_id=job.project_id,
            job_id=job.id,
            event_type="job.queued",
            payload=job_event_payload(job),
        )
        await self.repository.commit()
        await self.events.notify_after_commit(event)

    async def claim_job(self, job_id: uuid.UUID, worker_id: str) -> Job | None:
        """用行锁竞争领取任务；未领取到说明已被其他 Worker 处理。"""
        job = await self.repository.get(job_id, for_update=True, skip_locked=True)
        if job is None:
            return None
        if job.status not in {JobStatus.PENDING.value, JobStatus.QUEUED.value}:
            return None
        if job.cancel_requested_at is not None:
            return None
        if job.attempt_no >= job.max_attempts:
            job.status = JobStatus.FAILED.value
            job.error_code = ErrorCode.WORKER_LEASE_EXPIRED
            job.error_message = "任务执行次数已耗尽"
            job.finished_at = utc_now()
            event = await self._stage_event(job, "job.failed")
            await self.repository.commit()
            await self.events.notify_after_commit(event)
            return None
        now = utc_now()
        job.attempt_no += 1
        job.status = JobStatus.RUNNING.value
        job.worker_id = worker_id
        job.lease_expires_at = now + timedelta(seconds=self.settings.job_lease_seconds)
        job.last_heartbeat_at = now
        job.started_at = job.started_at or now
        job.stage = None
        job.error_code = None
        job.error_message = None
        attempt = JobAttempt(
            job_id=job.id,
            attempt_no=job.attempt_no,
            worker_id=worker_id,
            status=JobAttemptStatus.RUNNING.value,
            stage=job.stage,
            input_snapshot=job.input_payload,
            started_at=now,
        )
        self.session.add(attempt)
        event = await self._stage_event(job, "job.started")
        await self.repository.commit()
        await self.events.notify_after_commit(event)
        return job

    async def heartbeat(
        self,
        job_id: uuid.UUID,
        worker_id: str,
        *,
        attempt_no: int | None = None,
    ) -> bool:
        job = await self.repository.get(job_id, for_update=True)
        if (
            job is None
            or not self._claim_matches(job, worker_id, attempt_no)
            or job.status
            not in {
                JobStatus.RUNNING.value,
                JobStatus.WAITING_PROVIDER.value,
                JobStatus.WAITING_REVIEW.value,
            }
        ):
            return False
        now = utc_now()
        job.last_heartbeat_at = now
        job.lease_expires_at = now + timedelta(seconds=self.settings.job_lease_seconds)
        await self.repository.commit()
        return True

    async def update_progress(
        self,
        job_id: uuid.UUID,
        worker_id: str,
        *,
        attempt_no: int | None = None,
        progress: float,
        stage: str | None = None,
    ) -> None:
        job = await self.repository.get(job_id, for_update=True)
        if job is None or not self._claim_matches(job, worker_id, attempt_no):
            raise ResourceNotFound("任务领取关系不存在")
        if not 0 <= progress <= 100:
            raise AppError(422, ErrorCode.VALIDATION_ERROR, "progress 必须在 0～100")
        previous_stage = job.stage
        job.progress = Decimal(str(progress))
        if stage is not None:
            job.stage = stage
        event_type = "job.stage_changed" if stage != previous_stage else "job.progress"
        event = await self._stage_event(job, event_type)
        await self.repository.commit()
        await self.events.notify_after_commit(event)

    async def set_waiting(
        self,
        job_id: uuid.UUID,
        worker_id: str,
        *,
        attempt_no: int | None = None,
        status: JobStatus,
        reason: str,
    ) -> None:
        if status not in {JobStatus.WAITING_PROVIDER, JobStatus.WAITING_REVIEW}:
            raise InvalidStateTransition("等待状态只能是 WAITING_PROVIDER 或 WAITING_REVIEW")
        job = await self.repository.get(job_id, for_update=True)
        if job is None or not self._claim_matches(job, worker_id, attempt_no):
            raise ResourceNotFound("任务领取关系不存在")
        self._transition(job, status)
        job.waiting_reason = reason
        # 等待外部结果时释放租约，避免长时间占用 Worker。
        job.lease_expires_at = None
        job.last_heartbeat_at = utc_now()
        await self._release_attempt(job, JobAttemptStatus.RUNNING, stage=job.stage)
        event_type = (
            "job.waiting_provider" if status is JobStatus.WAITING_PROVIDER else "job.waiting_review"
        )
        event = await self._stage_event(job, event_type)
        await self.repository.commit()
        await self.events.notify_after_commit(event)

    async def complete(
        self,
        job_id: uuid.UUID,
        worker_id: str,
        *,
        attempt_no: int | None = None,
        output_payload: dict | None = None,
    ) -> None:
        job = await self.repository.get(job_id, for_update=True)
        if job is None or (worker_id is not None and job.worker_id != worker_id):
            raise ResourceNotFound("任务领取关系不存在")
        if attempt_no is not None and job.attempt_no != attempt_no:
            return
        if job.status in {JobStatus.CANCELLING.value, JobStatus.CANCELLED.value}:
            raise InvalidStateTransition("已取消任务不能完成")
        self._transition(job, JobStatus.SUCCEEDED)
        job.output_payload = output_payload
        job.progress = Decimal("100")
        job.waiting_reason = None
        job.lease_expires_at = None
        finished_at = utc_now()
        job.finished_at = finished_at
        await self._finish_attempt(job, JobAttemptStatus.SUCCEEDED, output_payload)
        await self._resolve_retry_ancestors(job, resolved_at=finished_at)
        event = await self._stage_event(job, "job.succeeded")
        await self.repository.commit()
        await self.events.notify_after_commit(event)

    async def _resolve_retry_ancestors(self, job: Job, *, resolved_at: datetime) -> None:
        current = job
        visited = {job.id}
        while current.parent_job_id is not None and current.parent_job_id not in visited:
            parent = await self.repository.get(current.parent_job_id, for_update=True)
            if parent is None:
                break
            visited.add(parent.id)
            if parent.status == JobStatus.FAILED.value and parent.retry_resolved_by_job_id is None:
                parent.retry_resolved_by_job_id = job.id
                parent.retry_resolved_at = resolved_at
            current = parent

    async def fail(
        self,
        job_id: uuid.UUID,
        worker_id: str | None,
        *,
        attempt_no: int | None = None,
        error_code: str,
        message: str,
    ) -> None:
        job = await self.repository.get(job_id, for_update=True)
        if job is None:
            raise ResourceNotFound("任务不存在")
        if not self._claim_matches(job, worker_id, attempt_no):
            # 租约恢复后任务可能已被重新排队或由其他 Worker 领取。
            # 旧 Worker 只能退出，不能覆盖新的任务状态。
            return
        if job.status in {JobStatus.SUCCEEDED.value, JobStatus.CANCELLED.value}:
            return
        if job.status != JobStatus.FAILED.value:
            self._transition(job, JobStatus.FAILED)
        job.error_code = error_code
        job.error_message = message
        job.lease_expires_at = None
        job.finished_at = utc_now()
        await self._finish_attempt(
            job,
            JobAttemptStatus.FAILED,
            error_code=error_code,
            error_message=message,
        )
        event = await self._stage_event(job, "job.failed")
        await self.repository.commit()
        await self.events.notify_after_commit(event)

    async def request_cancel(self, job_id: uuid.UUID, user_id: uuid.UUID) -> Job:
        job, event = await self.request_cancel_in_transaction(job_id, user_id)
        if event is not None:
            await self.repository.commit()
            await self.events.notify_after_commit(event)
        return job

    async def request_cancel_in_transaction(self, job_id: uuid.UUID, user_id: uuid.UUID):
        """请求协作式取消；调用方负责提交事务和事件通知。"""
        job = await self.repository.get_for_user(job_id, user_id, for_update=True)
        if job is None:
            raise ResourceNotFound("任务不存在")
        status = JobStatus(job.status)
        if status in {JobStatus.CANCELLING, JobStatus.CANCELLED}:
            return job, None
        if status in TERMINAL_JOB_STATUSES:
            raise InvalidStateTransition("终态任务不能取消")
        self._transition(job, JobStatus.CANCELLING)
        now = utc_now()
        job.cancel_requested_at = now
        await request_provider_cancellation(
            self.session,
            job_id=job.id,
            requested_at=now,
        )
        event = await self._stage_event(job, "job.cancelling")
        return job, event

    async def worker_should_stop(
        self,
        job_id: uuid.UUID,
        *,
        worker_id: str | None = None,
        attempt_no: int | None = None,
    ) -> bool:
        job = await self.repository.get(job_id)
        return (
            job is None
            or not self._claim_matches(job, worker_id, attempt_no)
            or job.status
            in {
                JobStatus.CANCELLING.value,
                JobStatus.CANCELLED.value,
            }
        )

    async def confirm_cancelled(
        self,
        job_id: uuid.UUID,
        worker_id: str | None = None,
        *,
        attempt_no: int | None = None,
    ) -> Job:
        job = await self.repository.get(job_id, for_update=True)
        if job is None:
            raise ResourceNotFound("任务不存在")
        if attempt_no is not None and job.attempt_no != attempt_no:
            return job
        if job.status == JobStatus.CANCELLED.value:
            return job
        if job.status != JobStatus.CANCELLING.value:
            raise InvalidStateTransition("只有 CANCELLING 任务可以确认取消")
        if worker_id is not None and job.worker_id not in {None, worker_id}:
            raise ResourceNotFound("任务领取关系不存在")
        self._transition(job, JobStatus.CANCELLED)
        now = utc_now()
        job.cancelled_at = now
        job.finished_at = now
        job.lease_expires_at = None
        await self._finish_attempt(job, JobAttemptStatus.CANCELLED)
        event = await self._stage_event(job, "job.cancelled")
        await self.repository.commit()
        await self.events.notify_after_commit(event)
        return job

    async def retry_job(self, job_id: uuid.UUID, user_id: uuid.UUID) -> Job:
        retried, event = await self.retry_job_in_transaction(job_id, user_id)
        await self.repository.commit()
        await self.events.notify_after_commit(event)
        return retried

    async def retry_job_in_transaction(self, job_id: uuid.UUID, user_id: uuid.UUID):
        """供幂等 Router 将新 Job、事件和幂等快照放入同一事务。"""
        original = await self.repository.get_for_user(job_id, user_id, for_update=True)
        if original is None:
            raise ResourceNotFound("任务不存在")
        if original.status != JobStatus.FAILED.value:
            raise AppError(409, ErrorCode.JOB_NOT_RETRYABLE, "只有失败任务可以重试")
        ensure_retryable(original.error_code)
        children = await self.repository.retry_children([original.id], user_id)
        existing_child_id = children.get(original.id)
        if existing_child_id is not None:
            raise AppError(
                409,
                ErrorCode.JOB_ALREADY_RETRIED,
                "该任务已创建后续重试任务，请从最新失败任务继续重试",
                details={"retry_job_id": str(existing_child_id)},
            )
        try:
            if original.job_type == "VIDEO_GENERATION_BATCH":
                from app.modules.jobs.video_retry import retry_video_generation

                return await retry_video_generation(self, original)
            retried = Job(
                user_id=original.user_id,
                project_id=original.project_id,
                parent_job_id=original.id,
                job_type=original.job_type,
                status=JobStatus.PENDING.value,
                input_payload=original.input_payload,
                queue_name=original.queue_name,
                priority=original.priority,
                max_attempts=original.max_attempts,
            )
            self.session.add(retried)
            await self.session.flush()
        except IntegrityError as exc:
            raise AppError(
                409,
                ErrorCode.JOB_ALREADY_RETRIED,
                "该任务已创建后续重试任务，请从最新失败任务继续重试",
            ) from exc
        event = await self._stage_event(retried, "job.created")
        return retried, event

    async def recover_expired_leases(self, now: datetime | None = None) -> dict[str, int]:
        return await recover_expired_leases(self, now)

    async def stats(self, user_id: uuid.UUID, now: datetime | None = None) -> JobStatsOut:
        return await load_job_stats(self.session, user_id, now)

    def _transition(self, job: Job, target: JobStatus) -> None:
        transition_job(job, target)

    async def _stage_event(self, job: Job, event_type: str):
        return await self.events.stage_event(
            user_id=job.user_id,
            project_id=job.project_id,
            job_id=job.id,
            event_type=event_type,
            payload=job_event_payload(job),
        )

    async def _finish_attempt(
        self,
        job: Job,
        status: JobAttemptStatus,
        output: dict | None = None,
        *,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        attempt = await self.repository.get_attempt(job.id, job.attempt_no)
        if attempt is None:
            return
        attempt.status = status.value
        attempt.output_snapshot = output
        attempt.error_code = error_code
        attempt.error_message = error_message
        attempt.finished_at = utc_now()

    async def _release_attempt(
        self,
        job: Job,
        status: JobAttemptStatus,
        *,
        stage: str | None,
    ) -> None:
        attempt = await self.repository.get_attempt(job.id, job.attempt_no)
        if attempt is None:
            return
        attempt.status = status.value
        attempt.stage = stage
        attempt.finished_at = utc_now()

"""Worker 租约过期与未启动取消请求的恢复。"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from app.core.constants import JobAttemptStatus, JobStatus
from app.core.error_codes import ErrorCode
from app.utils.datetime import utc_now

if TYPE_CHECKING:
    from app.modules.jobs.service import JobService


async def recover_expired_leases(
    service: JobService,
    now: datetime | None = None,
) -> dict[str, int]:
    """
    恢复租约过期的 RUNNING 任务和无 Worker 的 CANCELLING 任务。

    仍有执行次数时重新回到 QUEUED，由 Dispatcher 再次投递；次数耗尽才失败。
    """
    current = now or utc_now()
    jobs = await service.repository.list_expired_leases(current)
    unstarted = await service.repository.list_unstarted_cancelling()
    known_ids = {job.id for job in jobs}
    jobs.extend(job for job in unstarted if job.id not in known_ids)
    recovered = 0
    failed = 0
    for job in jobs:
        if job.status == JobStatus.CANCELLING.value:
            service._transition(job, JobStatus.CANCELLED)
            job.cancelled_at = current
            job.finished_at = current
            job.lease_expires_at = None
            await service._finish_attempt(job, JobAttemptStatus.CANCELLED)
            await service._stage_event(job, "job.cancelled")
            recovered += 1
            continue
        await service._finish_attempt(
            job,
            JobAttemptStatus.FAILED,
            error_code=ErrorCode.WORKER_LEASE_EXPIRED,
            error_message="Worker 租约过期",
        )
        job.worker_id = None
        job.lease_expires_at = None
        job.last_heartbeat_at = current
        if job.attempt_no < job.max_attempts:
            job.status = JobStatus.QUEUED.value
            job.error_code = ErrorCode.WORKER_LEASE_EXPIRED
            job.error_message = "Worker 租约过期，等待重新投递"
            await service._stage_event(job, "job.queued")
            recovered += 1
        else:
            job.status = JobStatus.FAILED.value
            job.error_code = ErrorCode.WORKER_LEASE_EXPIRED
            job.error_message = "Worker 租约过期且执行次数耗尽"
            job.finished_at = current
            await service._stage_event(job, "job.failed")
            failed += 1
    if jobs:
        await service.repository.commit()
    return {"recovered": recovered, "failed": failed}

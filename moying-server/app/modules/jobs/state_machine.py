"""Job 冻结状态转换表。"""

from app.core.constants import JobStatus
from app.core.exceptions import InvalidStateTransition
from app.db.models.job import Job

ALLOWED_TRANSITIONS: dict[JobStatus, set[JobStatus]] = {
    JobStatus.PENDING: {JobStatus.QUEUED, JobStatus.CANCELLING, JobStatus.FAILED},
    JobStatus.QUEUED: {JobStatus.RUNNING, JobStatus.CANCELLING, JobStatus.FAILED},
    JobStatus.RUNNING: {
        JobStatus.WAITING_PROVIDER,
        JobStatus.WAITING_REVIEW,
        JobStatus.SUCCEEDED,
        JobStatus.FAILED,
        JobStatus.CANCELLING,
    },
    JobStatus.WAITING_PROVIDER: {
        JobStatus.RUNNING,
        JobStatus.SUCCEEDED,
        JobStatus.FAILED,
        JobStatus.CANCELLING,
    },
    JobStatus.WAITING_REVIEW: {
        JobStatus.RUNNING,
        JobStatus.SUCCEEDED,
        JobStatus.FAILED,
        JobStatus.CANCELLING,
    },
    JobStatus.CANCELLING: {JobStatus.CANCELLED, JobStatus.FAILED},
    JobStatus.SUCCEEDED: set(),
    JobStatus.FAILED: set(),
    JobStatus.CANCELLED: set(),
}


def transition_job(job: Job, target: JobStatus) -> None:
    """只允许状态机声明的转换；同状态转换保持幂等。"""
    current = JobStatus(job.status)
    if current is target:
        return
    if target not in ALLOWED_TRANSITIONS[current]:
        raise InvalidStateTransition(f"任务状态不能从 {current.value} 转为 {target.value}")
    job.status = target.value

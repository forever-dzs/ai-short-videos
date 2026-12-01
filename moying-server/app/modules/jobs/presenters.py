"""Job API DTO 组装与脱敏。"""

from app.core.constants import JobStatus
from app.db.models.job import Job
from app.modules.jobs.retry_policy import is_retryable_error
from app.modules.jobs.schemas import JobAccepted, JobOut
from app.utils.json import sanitize_output_summary, sanitize_summary


def job_to_out(
    job: Job,
    *,
    has_retry_child: bool = False,
    retry_child_job_id=None,
) -> JobOut:
    return JobOut(
        id=job.id,
        user_id=job.user_id,
        project_id=job.project_id,
        parent_job_id=job.parent_job_id,
        job_type=job.job_type,
        status=job.status,
        stage=job.stage,
        progress=float(job.progress) if job.progress is not None else None,
        waiting_reason=job.waiting_reason,
        attempt_no=job.attempt_no,
        max_attempts=job.max_attempts,
        retryable=(
            job.status == JobStatus.FAILED.value
            and not has_retry_child
            and is_retryable_error(job.error_code)
        ),
        has_retry_child=has_retry_child,
        retry_child_job_id=retry_child_job_id,
        retry_resolved_by_job_id=job.retry_resolved_by_job_id,
        retry_resolved_at=job.retry_resolved_at,
        input_summary=sanitize_summary(job.input_payload),
        output_payload=(
            sanitize_output_summary(job.output_payload) if job.output_payload is not None else None
        ),
        error_code=job.error_code,
        error_message=job.error_message,
        started_at=job.started_at,
        finished_at=job.finished_at,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def job_accepted(job: Job) -> JobAccepted:
    return JobAccepted(
        job_id=job.id,
        status=job.status,
        accepted_at=job.created_at,
    )

"""Job SSE 公共载荷。"""

from app.db.models.job import Job
from app.utils.datetime import utc_now


def job_event_payload(job: Job) -> dict:
    return {
        "job_id": str(job.id),
        "project_id": str(job.project_id) if job.project_id else None,
        "status": job.status,
        "stage": job.stage,
        "progress": float(job.progress) if job.progress is not None else None,
        "waiting_reason": job.waiting_reason,
        "error_code": job.error_code,
        "ts": utc_now().isoformat(),
    }

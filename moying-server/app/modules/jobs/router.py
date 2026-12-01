"""Job、统计与事件补偿 HTTP 路由。"""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_current_user,
    get_event_bus,
    settings_dependency,
)
from app.core.config import Settings
from app.core.constants import JobStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.core.idempotency import IdempotencyService, idempotency_key_header
from app.core.pagination import Page, PageParams, page_params
from app.core.response import ApiResponse, success_response
from app.db.models.user import User
from app.db.session import get_db
from app.modules.jobs.batch_service import JobBatchService
from app.modules.jobs.presenters import job_accepted, job_to_out
from app.modules.jobs.schemas import (
    BatchJobRequest,
    BatchJobResult,
    JobAccepted,
    JobAttemptOut,
    JobOut,
    JobStatsOut,
)
from app.modules.jobs.service import JobService
from app.realtime.event_bus import RedisEventBus
from app.realtime.event_schemas import EventCompensationPage
from app.realtime.event_service import EventService

router = APIRouter(prefix="/jobs", tags=["Jobs"])


@router.get("/events", response_model=ApiResponse[EventCompensationPage])
async def compensate_events(
    after_id: int = Query(default=0, ge=0),
    job_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[EventCompensationPage]:
    if job_id is not None:
        await JobService(session, settings).get(job_id, current_user.id)
    result = await EventService(session, settings).compensation(
        user_id=current_user.id,
        after_id=after_id,
        job_id=job_id,
    )
    return success_response(result)


@router.get("/stats", response_model=ApiResponse[JobStatsOut])
async def job_stats(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[JobStatsOut]:
    service = JobService(session, settings)
    return success_response(await service.stats(current_user.id))


@router.get("/active", response_model=ApiResponse[list[JobOut]])
async def list_active_jobs(
    script_id: uuid.UUID | None = Query(default=None),
    episode_id: uuid.UUID | None = Query(default=None),
    project_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[list[JobOut]]:
    service = JobService(session, settings)
    if script_id is not None:
        items = await service.list_active_downstream_for_script(
            user_id=current_user.id,
            script_id=script_id,
        )
    elif episode_id is not None:
        items = await service.list_active_downstream_for_episode(
            user_id=current_user.id,
            episode_id=episode_id,
        )
    elif project_id is not None:
        items = await service.list_active_for_project(
            user_id=current_user.id,
            project_id=project_id,
        )
    else:
        raise AppError(
            422,
            ErrorCode.VALIDATION_ERROR,
            "script_id、episode_id 或 project_id 至少提供一个",
        )
    return success_response(items)


@router.post("/batch-cancel", response_model=ApiResponse[BatchJobResult])
async def batch_cancel(
    payload: BatchJobRequest,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[BatchJobResult] | JSONResponse:
    endpoint = "POST /jobs/batch-cancel"
    idempotency = IdempotencyService(session, settings)
    replay = await idempotency.begin(
        user_id=current_user.id,
        endpoint=endpoint,
        key=idempotency_key,
        request_payload=payload.model_dump(mode="json"),
    )
    if replay is not None:
        return JSONResponse(status_code=replay.status_code, content=replay.payload)
    try:
        batch = JobBatchService(session, settings, event_bus)
        result, events = await batch.cancel_in_transaction(
            user_id=current_user.id,
            job_ids=payload.job_ids,
        )
        envelope = success_response(result)
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=200,
            response_payload=envelope.model_dump(mode="json"),
        )
        await session.commit()
        await batch.notify_after_commit(events)
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.post("/batch-retry", response_model=ApiResponse[BatchJobResult])
async def batch_retry(
    payload: BatchJobRequest,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[BatchJobResult] | JSONResponse:
    endpoint = "POST /jobs/batch-retry"
    idempotency = IdempotencyService(session, settings)
    replay = await idempotency.begin(
        user_id=current_user.id,
        endpoint=endpoint,
        key=idempotency_key,
        request_payload=payload.model_dump(mode="json"),
    )
    if replay is not None:
        return JSONResponse(status_code=replay.status_code, content=replay.payload)
    try:
        batch = JobBatchService(session, settings, event_bus)
        result, events = await batch.retry_in_transaction(
            user_id=current_user.id,
            job_ids=payload.job_ids,
        )
        envelope = success_response(result)
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=200,
            response_payload=envelope.model_dump(mode="json"),
        )
        await session.commit()
        await batch.notify_after_commit(events)
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.get("", response_model=ApiResponse[Page[JobOut]])
async def list_jobs(
    job_status: JobStatus | None = Query(default=None, alias="status"),
    job_type: str | None = Query(default=None),
    project_id: uuid.UUID | None = Query(default=None),
    failed_only: bool = Query(default=False),
    include_resolved_failures: bool = Query(default=False),
    created_from: datetime | None = Query(default=None),
    created_to: datetime | None = Query(default=None),
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[Page[JobOut]]:
    service = JobService(session, settings)
    items, total = await service.list(
        current_user.id,
        status=job_status.value if job_status else None,
        job_type=job_type,
        project_id=project_id,
        failed_only=failed_only,
        include_resolved_failures=include_resolved_failures,
        created_from=created_from,
        created_to=created_to,
        offset=pagination.offset,
        limit=pagination.page_size,
    )
    return success_response(
        Page(
            items=items,
            total=total,
            page=pagination.page,
            page_size=pagination.page_size,
        )
    )


@router.get("/{job_id}", response_model=ApiResponse[JobOut])
async def get_job(
    job_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[JobOut]:
    service = JobService(session, settings)
    return success_response(await service.get_out(job_id, current_user.id))


@router.get("/{job_id}/attempts", response_model=ApiResponse[Page[JobAttemptOut]])
async def get_job_attempts(
    job_id: uuid.UUID,
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[Page[JobAttemptOut]]:
    service = JobService(session, settings)
    items, total = await service.list_attempts(
        job_id,
        current_user.id,
        offset=pagination.offset,
        limit=pagination.page_size,
    )
    return success_response(
        Page(
            items=items,
            total=total,
            page=pagination.page,
            page_size=pagination.page_size,
        )
    )


@router.post("/{job_id}/cancel", response_model=ApiResponse[JobOut])
async def cancel_job(
    job_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[JobOut]:
    service = JobService(session, settings, event_bus)
    job = await service.request_cancel(job_id, current_user.id)
    return success_response(job_to_out(job))


@router.post(
    "/{job_id}/retry",
    response_model=ApiResponse[JobAccepted],
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_job(
    job_id: uuid.UUID,
    response: Response,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[JobAccepted] | JSONResponse:
    endpoint = "POST /jobs/{id}/retry"
    idempotency = IdempotencyService(session, settings)
    replay = await idempotency.begin(
        user_id=current_user.id,
        endpoint=endpoint,
        key=idempotency_key,
        request_payload={"job_id": str(job_id)},
    )
    if replay is not None:
        return JSONResponse(status_code=replay.status_code, content=replay.payload)
    try:
        service = JobService(session, settings, event_bus)
        job, event = await service.retry_job_in_transaction(job_id, current_user.id)
        envelope = success_response(job_accepted(job), message="任务已受理")
        payload = envelope.model_dump(mode="json")
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=202,
            response_payload=payload,
            resource_ids={"job_id": str(job.id)},
        )
        await session.commit()
        await event_bus.notify(str(job.user_id), event.id)
        response.status_code = 202
        return envelope
    except Exception:
        await session.rollback()
        raise

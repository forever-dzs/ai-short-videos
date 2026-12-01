"""Script HTTP 路由。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_event_bus, settings_dependency
from app.api.v1.common import DeleteResult, RestoreResult
from app.core.config import Settings
from app.core.idempotency import IdempotencyService, idempotency_key_header
from app.core.pagination import Page, PageParams, page_params
from app.core.response import ApiResponse, success_response
from app.db.models.user import User
from app.db.session import get_db
from app.modules.deletions.service import ResourceDeletionService
from app.modules.jobs.schemas import JobAccepted
from app.modules.scripts.schemas import (
    GenerateScriptRequest,
    SaveScriptRequest,
    ScriptOut,
    ScriptVersionOut,
    SplitEpisodesRequest,
)
from app.modules.scripts.service import ScriptService
from app.realtime.event_bus import RedisEventBus

router = APIRouter(tags=["Scripts"])


@router.get(
    "/projects/{project_id}/scripts",
    response_model=ApiResponse[Page[ScriptOut]],
)
async def list_scripts(
    project_id: uuid.UUID,
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[Page[ScriptOut]]:
    items, total = await ScriptService(session, settings, event_bus).list(
        user_id=current_user.id,
        project_id=project_id,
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


@router.post(
    "/projects/{project_id}/scripts/generate",
    response_model=ApiResponse[JobAccepted],
    status_code=status.HTTP_202_ACCEPTED,
)
async def generate_script(
    project_id: uuid.UUID,
    payload: GenerateScriptRequest,
    response: Response,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[JobAccepted] | JSONResponse:
    endpoint = f"POST /projects/{project_id}/scripts/generate"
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
        service = ScriptService(session, settings, event_bus)
        script, job, event = await service.create_generation_in_transaction(
            user=current_user,
            project_id=project_id,
            payload=payload,
        )
        envelope = success_response(ScriptService.accepted(job), message="任务已受理")
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=202,
            response_payload=envelope.model_dump(mode="json"),
            resource_ids={"job_id": str(job.id), "script_id": str(script.id)},
        )
        await session.commit()
        await event_bus.notify(str(job.user_id), event.id)
        response.status_code = 202
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.get("/scripts/{script_id}", response_model=ApiResponse[ScriptOut])
async def get_script(
    script_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[ScriptOut]:
    return success_response(
        await ScriptService(session, settings, event_bus).get_out(
            script_id,
            current_user.id,
        )
    )


@router.put("/scripts/{script_id}", response_model=ApiResponse[ScriptOut])
async def save_script(
    script_id: uuid.UUID,
    payload: SaveScriptRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[ScriptOut]:
    return success_response(
        await ScriptService(session, settings, event_bus).save(
            script_id=script_id,
            user_id=current_user.id,
            payload=payload,
        )
    )


@router.get(
    "/scripts/{script_id}/versions",
    response_model=ApiResponse[Page[ScriptVersionOut]],
)
async def list_script_versions(
    script_id: uuid.UUID,
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[Page[ScriptVersionOut]]:
    items, total = await ScriptService(session, settings, event_bus).versions(
        script_id=script_id,
        user_id=current_user.id,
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


@router.post(
    "/scripts/{script_id}/split-episodes",
    response_model=ApiResponse[JobAccepted],
    status_code=status.HTTP_202_ACCEPTED,
)
async def split_episodes(
    script_id: uuid.UUID,
    payload: SplitEpisodesRequest,
    response: Response,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[JobAccepted] | JSONResponse:
    endpoint = f"POST /scripts/{script_id}/split-episodes"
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
        service = ScriptService(session, settings, event_bus)
        job, event = await service.create_split_job_in_transaction(
            user=current_user,
            script_id=script_id,
            payload=payload,
        )
        envelope = success_response(ScriptService.accepted(job), message="任务已受理")
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=202,
            response_payload=envelope.model_dump(mode="json"),
            resource_ids={"job_id": str(job.id), "script_id": str(script_id)},
        )
        await session.commit()
        await event_bus.notify(str(job.user_id), event.id)
        response.status_code = 202
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.delete("/scripts/{script_id}", response_model=ApiResponse[DeleteResult])
async def delete_script(
    script_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[DeleteResult]:
    return success_response(
        await ResourceDeletionService(session, settings, event_bus).delete_one(
            user_id=current_user.id,
            resource_type="SCRIPT",
            resource_id=script_id,
        )
    )


@router.post("/scripts/{script_id}/restore", response_model=ApiResponse[RestoreResult])
async def restore_script(
    script_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[RestoreResult]:
    return success_response(
        await ResourceDeletionService(session, settings, event_bus).restore_one(
            user_id=current_user.id,
            resource_type="SCRIPT",
            resource_id=script_id,
        )
    )

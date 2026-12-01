"""Novel HTTP 路由。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_current_user,
    get_event_bus,
    get_storage_service,
    settings_dependency,
)
from app.core.config import Settings
from app.core.idempotency import IdempotencyService, idempotency_key_header
from app.core.pagination import Page, PageParams, page_params
from app.core.response import ApiResponse, success_response
from app.db.models.user import User
from app.db.session import get_db
from app.media.storage import StorageService
from app.modules.jobs.schemas import JobAccepted
from app.modules.novels.schemas import (
    CompleteNovelUpload,
    NovelOut,
    NovelUploadCreate,
    NovelUploadTicket,
    ParseNovelRequest,
)
from app.modules.novels.service import NovelService
from app.realtime.event_bus import RedisEventBus

router = APIRouter(tags=["Novels"])


@router.post(
    "/projects/{project_id}/novels/upload",
    response_model=ApiResponse[NovelUploadTicket],
)
async def begin_novel_upload(
    project_id: uuid.UUID,
    payload: NovelUploadCreate,
    response: Response,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[NovelUploadTicket] | JSONResponse:
    endpoint = f"POST /projects/{project_id}/novels/upload"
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
        service = NovelService(session, settings, storage, event_bus)
        ticket = await service.begin_upload(
            user=current_user,
            project_id=project_id,
            payload=payload,
        )
        envelope = success_response(ticket)
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=200,
            response_payload=envelope.model_dump(mode="json"),
            resource_ids={
                "novel_id": str(ticket.novel_id),
                "media_object_id": str(ticket.media_object_id),
            },
        )
        await session.commit()
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.post(
    "/novels/{novel_id}/complete-upload",
    response_model=ApiResponse[NovelOut],
)
async def complete_novel_upload(
    novel_id: uuid.UUID,
    payload: CompleteNovelUpload,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[NovelOut] | JSONResponse:
    endpoint = f"POST /novels/{novel_id}/complete-upload"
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
        service = NovelService(session, settings, storage, event_bus)
        novel = await service.complete_upload(
            user_id=current_user.id,
            novel_id=novel_id,
            payload=payload,
        )
        envelope = success_response(novel)
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=200,
            response_payload=envelope.model_dump(mode="json"),
            resource_ids={"novel_id": str(novel.id)},
        )
        await session.commit()
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.get(
    "/projects/{project_id}/novels",
    response_model=ApiResponse[Page[NovelOut]],
)
async def list_novels(
    project_id: uuid.UUID,
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[Page[NovelOut]]:
    items, total = await NovelService(session, settings, storage, event_bus).list(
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


@router.get("/novels/{novel_id}", response_model=ApiResponse[NovelOut])
async def get_novel(
    novel_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[NovelOut]:
    novel = await NovelService(session, settings, storage, event_bus).get_out(
        novel_id,
        current_user.id,
    )
    return success_response(novel)


@router.post(
    "/novels/{novel_id}/parse",
    response_model=ApiResponse[JobAccepted],
    status_code=status.HTTP_202_ACCEPTED,
)
async def parse_novel(
    novel_id: uuid.UUID,
    response: Response,
    payload: ParseNovelRequest | None = None,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[JobAccepted] | JSONResponse:
    request_payload = payload or ParseNovelRequest()
    endpoint = f"POST /novels/{novel_id}/parse"
    idempotency = IdempotencyService(session, settings)
    replay = await idempotency.begin(
        user_id=current_user.id,
        endpoint=endpoint,
        key=idempotency_key,
        request_payload=request_payload.model_dump(mode="json"),
    )
    if replay is not None:
        return JSONResponse(status_code=replay.status_code, content=replay.payload)
    try:
        service = NovelService(session, settings, storage, event_bus)
        job, event = await service.create_parse_job_in_transaction(
            user=current_user,
            novel_id=novel_id,
            payload=request_payload,
        )
        envelope = success_response(
            NovelService.accepted(job),
            message="任务已受理",
        )
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=202,
            response_payload=envelope.model_dump(mode="json"),
            resource_ids={"job_id": str(job.id), "novel_id": str(novel_id)},
        )
        await session.commit()
        if event is not None:
            await event_bus.notify(str(job.user_id), event.id)
        response.status_code = 202
        return envelope
    except Exception:
        await session.rollback()
        raise

"""Episode HTTP 路由。"""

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
from app.modules.episodes.schemas import (
    EpisodeDetailOut,
    EpisodeOut,
    EpisodeVersionOut,
    SaveEpisodeRequest,
    SplitShotsRequest,
)
from app.modules.episodes.service import EpisodeService
from app.modules.jobs.schemas import JobAccepted
from app.realtime.event_bus import RedisEventBus

router = APIRouter(tags=["Episodes"])


@router.get(
    "/scripts/{script_id}/episodes",
    response_model=ApiResponse[Page[EpisodeOut]],
)
async def list_episodes(
    script_id: uuid.UUID,
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[Page[EpisodeOut]]:
    items, total = await EpisodeService(session, settings, event_bus).list(
        user_id=current_user.id,
        script_id=script_id,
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


@router.get("/episodes/{episode_id}", response_model=ApiResponse[EpisodeDetailOut])
async def get_episode(
    episode_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[EpisodeDetailOut]:
    return success_response(
        await EpisodeService(session, settings, event_bus).get_detail(
            episode_id,
            current_user.id,
        )
    )


@router.put("/episodes/{episode_id}", response_model=ApiResponse[EpisodeDetailOut])
async def save_episode(
    episode_id: uuid.UUID,
    payload: SaveEpisodeRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[EpisodeDetailOut]:
    return success_response(
        await EpisodeService(session, settings, event_bus).save(
            episode_id=episode_id,
            user_id=current_user.id,
            payload=payload,
        )
    )


@router.get(
    "/episodes/{episode_id}/versions",
    response_model=ApiResponse[Page[EpisodeVersionOut]],
)
async def list_episode_versions(
    episode_id: uuid.UUID,
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[Page[EpisodeVersionOut]]:
    items, total = await EpisodeService(session, settings, event_bus).versions(
        episode_id=episode_id,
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


@router.delete("/episodes/{episode_id}", response_model=ApiResponse[DeleteResult])
async def delete_episode(
    episode_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[DeleteResult]:
    return success_response(
        await ResourceDeletionService(session, settings, event_bus).delete_one(
            user_id=current_user.id,
            resource_type="EPISODE",
            resource_id=episode_id,
        )
    )


@router.post(
    "/episodes/{episode_id}/split-shots",
    response_model=ApiResponse[JobAccepted],
    status_code=status.HTTP_202_ACCEPTED,
)
async def split_shots(
    episode_id: uuid.UUID,
    payload: SplitShotsRequest,
    response: Response,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[JobAccepted] | JSONResponse:
    endpoint = f"POST /episodes/{episode_id}/split-shots"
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
        service = EpisodeService(session, settings, event_bus)
        job, event = await service.create_split_shots_job_in_transaction(
            user_id=current_user.id,
            episode_id=episode_id,
            payload=payload,
        )
        envelope = success_response(EpisodeService.accepted(job), message="任务已受理")
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=202,
            response_payload=envelope.model_dump(mode="json"),
            resource_ids={"job_id": str(job.id), "episode_id": str(episode_id)},
        )
        await session.commit()
        await event_bus.notify(str(job.user_id), event.id)
        response.status_code = 202
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.post("/episodes/{episode_id}/restore", response_model=ApiResponse[RestoreResult])
async def restore_episode(
    episode_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[RestoreResult]:
    return success_response(
        await ResourceDeletionService(session, settings, event_bus).restore_one(
            user_id=current_user.id,
            resource_type="EPISODE",
            resource_id=episode_id,
        )
    )

"""Storyboard HTTP 路由。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_current_user,
    get_event_bus,
    get_storage_service,
    settings_dependency,
)
from app.api.v1.common import DeleteResult, RestoreResult
from app.core.config import Settings
from app.core.pagination import Page, PageParams, page_params
from app.core.response import ApiResponse, success_response
from app.db.models.user import User
from app.db.session import get_db
from app.media.storage import StorageService
from app.modules.deletions.service import ResourceDeletionService
from app.modules.storyboards.schemas import (
    BindShotAssetsRequest,
    ShotDetailOut,
    ShotOut,
    UpdateShotPromptRequest,
    UpdateShotRequest,
)
from app.modules.storyboards.service import StoryboardService
from app.realtime.event_bus import RedisEventBus

router = APIRouter(tags=["Storyboard"])


@router.get(
    "/episodes/{episode_id}/shots",
    response_model=ApiResponse[Page[ShotOut]],
)
async def list_shots(
    episode_id: uuid.UUID,
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[Page[ShotOut]]:
    items, total = await StoryboardService(session, settings, storage=storage).list(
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


@router.get("/shots/{shot_id}", response_model=ApiResponse[ShotDetailOut])
async def get_shot(
    shot_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[ShotDetailOut]:
    return success_response(
        await StoryboardService(session, settings, storage=storage).detail(
            shot_id,
            current_user.id,
        )
    )


@router.put("/shots/{shot_id}", response_model=ApiResponse[ShotDetailOut])
async def update_shot(
    shot_id: uuid.UUID,
    payload: UpdateShotRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[ShotDetailOut]:
    return success_response(
        await StoryboardService(session, settings, storage=storage).update(
            shot_id=shot_id,
            user_id=current_user.id,
            payload=payload,
        )
    )


@router.put("/shots/{shot_id}/prompt", response_model=ApiResponse[ShotDetailOut])
async def update_shot_prompt(
    shot_id: uuid.UUID,
    payload: UpdateShotPromptRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[ShotDetailOut]:
    return success_response(
        await StoryboardService(session, settings, storage=storage).update_prompt(
            shot_id=shot_id,
            user_id=current_user.id,
            payload=payload,
        )
    )


@router.post("/shots/{shot_id}/assets", response_model=ApiResponse[ShotDetailOut])
async def bind_shot_assets(
    shot_id: uuid.UUID,
    payload: BindShotAssetsRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[ShotDetailOut]:
    return success_response(
        await StoryboardService(session, settings, storage=storage).bind_assets(
            shot_id=shot_id,
            user_id=current_user.id,
            payload=payload,
        )
    )


@router.delete("/shots/{shot_id}", response_model=ApiResponse[DeleteResult])
async def delete_shot(
    shot_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[DeleteResult]:
    return success_response(
        await ResourceDeletionService(session, settings, event_bus).delete_one(
            user_id=current_user.id,
            resource_type="SHOT",
            resource_id=shot_id,
        )
    )


@router.post("/shots/{shot_id}/restore", response_model=ApiResponse[RestoreResult])
async def restore_shot(
    shot_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[RestoreResult]:
    return success_response(
        await ResourceDeletionService(session, settings, event_bus).restore_one(
            user_id=current_user.id,
            resource_type="SHOT",
            resource_id=shot_id,
        )
    )

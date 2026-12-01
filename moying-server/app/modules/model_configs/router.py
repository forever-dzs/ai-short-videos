"""ModelConfig HTTP 路由。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, settings_dependency
from app.api.v1.common import DeleteResult
from app.core.config import Settings
from app.core.constants import DeleteStatus, ModelType
from app.core.pagination import Page, PageParams, page_params
from app.core.response import ApiResponse, success_response
from app.db.models.user import User
from app.db.session import get_db
from app.modules.model_configs.schemas import (
    ModelConfigCreate,
    ModelConfigDraftTest,
    ModelConfigOut,
    ModelConfigUpdate,
    ModelTestResultOut,
)
from app.modules.model_configs.service import ModelConfigService
from app.providers.registry import build_provider_registry

router = APIRouter(prefix="/model-configs", tags=["ModelConfig"])


@router.get("", response_model=ApiResponse[Page[ModelConfigOut]])
async def list_model_configs(
    model_type: ModelType | None = Query(default=None),
    include_internal: bool = Query(default=True),
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[Page[ModelConfigOut]]:
    service = ModelConfigService(session, settings, build_provider_registry(settings))
    items, total = await service.list(
        current_user.id,
        model_type=model_type,
        offset=pagination.offset,
        limit=pagination.page_size,
        include_internal=include_internal,
    )
    return success_response(
        Page(
            items=items,
            total=total,
            page=pagination.page,
            page_size=pagination.page_size,
        )
    )


@router.post("", response_model=ApiResponse[ModelConfigOut])
async def create_model_config(
    payload: ModelConfigCreate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[ModelConfigOut]:
    service = ModelConfigService(session, settings, build_provider_registry(settings))
    return success_response(await service.create(current_user.id, payload))


@router.post("/test-draft", response_model=ApiResponse[ModelTestResultOut])
async def test_model_config_draft(
    payload: ModelConfigDraftTest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[ModelTestResultOut]:
    service = ModelConfigService(session, settings, build_provider_registry(settings))
    return success_response(await service.test_draft(current_user.id, payload))


@router.post("/test-and-create", response_model=ApiResponse[ModelConfigOut])
async def test_and_create_model_config(
    payload: ModelConfigCreate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[ModelConfigOut]:
    service = ModelConfigService(session, settings, build_provider_registry(settings))
    return success_response(await service.test_and_create(current_user.id, payload))


@router.get("/{config_id}", response_model=ApiResponse[ModelConfigOut])
async def get_model_config(
    config_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[ModelConfigOut]:
    service = ModelConfigService(session, settings, build_provider_registry(settings))
    return success_response(await service.get(config_id, current_user.id))


@router.put("/{config_id}", response_model=ApiResponse[ModelConfigOut])
async def update_model_config(
    config_id: uuid.UUID,
    payload: ModelConfigUpdate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[ModelConfigOut]:
    service = ModelConfigService(session, settings, build_provider_registry(settings))
    return success_response(await service.update(config_id, current_user.id, payload))


@router.put("/{config_id}/test-and-update", response_model=ApiResponse[ModelConfigOut])
async def test_and_update_model_config(
    config_id: uuid.UUID,
    payload: ModelConfigUpdate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[ModelConfigOut]:
    service = ModelConfigService(session, settings, build_provider_registry(settings))
    saved = await service.test_and_update(
        config_id,
        current_user.id,
        payload,
    )
    return success_response(saved)
@router.delete("/{config_id}", response_model=ApiResponse[DeleteResult])
async def delete_model_config(
    config_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[DeleteResult]:
    service = ModelConfigService(session, settings, build_provider_registry(settings))
    config = await service.delete(config_id, current_user.id)
    return success_response(
        DeleteResult(
            resource_type="MODEL_CONFIG",
            resource_id=config.id,
            status=DeleteStatus.DELETED,
            message="已删除",
        )
    )


@router.post("/{config_id}/test", response_model=ApiResponse[ModelTestResultOut])
async def test_model_config(
    config_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[ModelTestResultOut]:
    service = ModelConfigService(session, settings, build_provider_registry(settings))
    return success_response(await service.test(config_id, current_user.id))

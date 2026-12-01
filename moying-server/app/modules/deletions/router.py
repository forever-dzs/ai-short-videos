"""统一批量删除接口。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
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
from app.modules.deletions.permanent import PermanentDeletionService
from app.modules.deletions.recycle_bin import RecycleBinService
from app.modules.deletions.schemas import (
    BatchDeleteRequest,
    BatchDeleteResult,
    BatchRestoreRequest,
    BatchRestoreResult,
    PermanentDeleteBatchResult,
    PermanentDeleteItemResult,
    PermanentDeleteRequest,
    RecycleBinDetailOut,
    RecycleBinItemOut,
    RecycleBinStatus,
    ResourceDeleteType,
)
from app.modules.deletions.service import ResourceDeletionService
from app.realtime.event_bus import RedisEventBus

router = APIRouter(prefix="/resources", tags=["Resources"])


@router.get(
    "/recycle-bin",
    response_model=ApiResponse[Page[RecycleBinItemOut]],
)
async def list_recycle_bin(
    resource_type: ResourceDeleteType | None = Query(default=None),
    project_id: uuid.UUID | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=160),
    status: RecycleBinStatus | None = Query(default=None),
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[Page[RecycleBinItemOut]]:
    items, total = await RecycleBinService(session, settings, storage).list(
        user_id=current_user.id,
        resource_type=resource_type,
        project_id=project_id,
        keyword=keyword,
        status=status,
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


@router.get(
    "/recycle-bin/{batch_id}",
    response_model=ApiResponse[RecycleBinDetailOut],
)
async def get_recycle_bin_item(
    batch_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[RecycleBinDetailOut]:
    item = await RecycleBinService(session, settings, storage).detail(
        user_id=current_user.id,
        batch_id=batch_id,
    )
    return success_response(item)


@router.delete(
    "/recycle-bin/{batch_id}",
    response_model=ApiResponse[PermanentDeleteItemResult],
)
async def permanently_delete_recycle_bin_item(
    batch_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[PermanentDeleteItemResult]:
    item = await PermanentDeletionService(session, storage).purge_one(
        user_id=current_user.id,
        batch_id=batch_id,
    )
    return success_response(item, message=item.message)


@router.post(
    "/recycle-bin/batch-delete",
    response_model=ApiResponse[PermanentDeleteBatchResult],
)
async def permanently_delete_recycle_bin_batch(
    payload: PermanentDeleteRequest,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[PermanentDeleteBatchResult] | JSONResponse:
    endpoint = "POST /resources/recycle-bin/batch-delete"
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
        service = PermanentDeletionService(session, storage)
        result, media_files = await service.purge_batches(
            user_id=current_user.id,
            batch_ids=payload.batch_ids,
            commit=False,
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
        await service.cleanup_storage(media_files)
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.post(
    "/batch-restore",
    response_model=ApiResponse[BatchRestoreResult],
)
async def batch_restore(
    payload: BatchRestoreRequest,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[BatchRestoreResult] | JSONResponse:
    endpoint = "POST /resources/batch-restore"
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
        service = ResourceDeletionService(session, settings)
        result = await service.batch_restore(
            user_id=current_user.id,
            payload=payload,
            commit=False,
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
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.post(
    "/batch-delete",
    response_model=ApiResponse[BatchDeleteResult],
)
async def batch_delete(
    payload: BatchDeleteRequest,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[BatchDeleteResult] | JSONResponse:
    endpoint = "POST /resources/batch-delete"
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
        service = ResourceDeletionService(session, settings, event_bus)
        result = await service.delete_batch(
            user_id=current_user.id,
            payload=payload,
            commit=False,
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
        await service.notify_after_commit()
        return envelope
    except Exception:
        await session.rollback()
        raise

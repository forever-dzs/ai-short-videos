"""Asset HTTP 路由。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_current_user,
    get_event_bus,
    get_storage_service,
    settings_dependency,
)
from app.api.v1.common import DeleteResult, RestoreResult
from app.core.config import Settings
from app.core.constants import AssetType
from app.core.idempotency import IdempotencyService, idempotency_key_header
from app.core.pagination import Page, PageParams, page_params
from app.core.response import ApiResponse, success_response
from app.db.models.user import User
from app.db.session import get_db
from app.media.storage import StorageService
from app.modules.assets.schemas import (
    AssetCreate,
    AssetImageDeleteBatchOut,
    AssetImageDeleteItemOut,
    AssetImageDeleteRequest,
    AssetImageUploadCreate,
    AssetImageUploadTicket,
    AssetOut,
    AssetReferenceOut,
    AssetUpdate,
    AssetVersionOut,
    CompleteAssetImageUpload,
)
from app.modules.assets.service import AssetService
from app.modules.deletions.service import ResourceDeletionService
from app.realtime.event_bus import RedisEventBus

router = APIRouter(prefix="/assets", tags=["Assets"])


@router.get("/export")
async def export_assets(
    asset_type: AssetType | None = Query(default=None),
    project_id: uuid.UUID | None = Query(default=None),
    script_id: uuid.UUID | None = Query(default=None),
    shot_id: uuid.UUID | None = Query(default=None),
    keyword: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> Response:
    content = await AssetService(session, settings).export_csv(
        user_id=current_user.id,
        asset_type=asset_type.value if asset_type else None,
        project_id=project_id,
        script_id=script_id,
        shot_id=shot_id,
        keyword=keyword,
    )
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="assets.csv"'},
    )


@router.get("", response_model=ApiResponse[Page[AssetOut]])
async def list_assets(
    asset_type: AssetType | None = Query(default=None),
    project_id: uuid.UUID | None = Query(default=None),
    script_id: uuid.UUID | None = Query(default=None),
    shot_id: uuid.UUID | None = Query(default=None),
    keyword: str | None = Query(default=None),
    has_image: bool = Query(default=False),
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[Page[AssetOut]]:
    items, total = await AssetService(session, settings, storage).list(
        user_id=current_user.id,
        asset_type=asset_type.value if asset_type else None,
        project_id=project_id,
        script_id=script_id,
        shot_id=shot_id,
        keyword=keyword,
        has_image=has_image,
        offset=pagination.offset,
        limit=pagination.page_size,
    )
    return success_response(
        Page(items=items, total=total, page=pagination.page, page_size=pagination.page_size)
    )


@router.post(
    "",
    response_model=ApiResponse[AssetOut],
    status_code=status.HTTP_201_CREATED,
)
async def create_asset(
    payload: AssetCreate,
    response: Response,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[AssetOut] | JSONResponse:
    endpoint = "POST /assets"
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
        asset = await AssetService(session, settings, storage).create(
            user_id=current_user.id,
            payload=payload,
            commit=False,
        )
        envelope = success_response(asset)
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=201,
            response_payload=envelope.model_dump(mode="json"),
            resource_ids={"asset_id": str(asset.id)},
        )
        await session.commit()
        response.status_code = 201
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.post(
    "/image-uploads",
    response_model=ApiResponse[AssetImageUploadTicket],
    status_code=status.HTTP_201_CREATED,
)
async def begin_asset_image_upload(
    payload: AssetImageUploadCreate,
    response: Response,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[AssetImageUploadTicket] | JSONResponse:
    endpoint = "POST /assets/image-uploads"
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
        ticket = await AssetService(session, settings, storage).begin_image_upload(
            user_id=current_user.id,
            payload=payload,
        )
        envelope = success_response(ticket)
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=201,
            response_payload=envelope.model_dump(mode="json"),
            resource_ids={
                "asset_id": str(ticket.asset_id),
                "media_object_id": str(ticket.media_object_id),
            },
        )
        await session.commit()
        response.status_code = 201
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.post(
    "/image-uploads/{asset_id}/complete",
    response_model=ApiResponse[AssetOut],
)
async def complete_asset_image_upload(
    asset_id: uuid.UUID,
    payload: CompleteAssetImageUpload,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[AssetOut] | JSONResponse:
    endpoint = f"POST /assets/image-uploads/{asset_id}/complete"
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
        asset = await AssetService(session, settings, storage).complete_image_upload(
            asset_id=asset_id,
            user_id=current_user.id,
            payload=payload,
        )
        envelope = success_response(asset)
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=200,
            response_payload=envelope.model_dump(mode="json"),
            resource_ids={"asset_id": str(asset.id)},
        )
        await session.commit()
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.get("/{asset_id}", response_model=ApiResponse[AssetOut])
async def get_asset(
    asset_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[AssetOut]:
    return success_response(
        await AssetService(session, settings, storage).get(asset_id, current_user.id)
    )


@router.put("/{asset_id}", response_model=ApiResponse[AssetOut])
async def update_asset(
    asset_id: uuid.UUID,
    payload: AssetUpdate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[AssetOut]:
    return success_response(
        await AssetService(session, settings, storage).update(
            asset_id=asset_id,
            user_id=current_user.id,
            payload=payload,
        )
    )


@router.get("/{asset_id}/versions", response_model=ApiResponse[Page[AssetVersionOut]])
async def list_asset_versions(
    asset_id: uuid.UUID,
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[Page[AssetVersionOut]]:
    items, total = await AssetService(session, settings, storage).versions(
        asset_id=asset_id,
        user_id=current_user.id,
        offset=pagination.offset,
        limit=pagination.page_size,
    )
    return success_response(
        Page(items=items, total=total, page=pagination.page, page_size=pagination.page_size)
    )


@router.get("/{asset_id}/references", response_model=ApiResponse[list[AssetReferenceOut]])
async def list_asset_references(
    asset_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[list[AssetReferenceOut]]:
    return success_response(
        await AssetService(session, settings).references(asset_id, current_user.id)
    )


@router.delete("/{asset_id}/image", response_model=ApiResponse[AssetImageDeleteItemOut])
async def delete_asset_image(
    asset_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[AssetImageDeleteItemOut]:
    service = AssetService(session, settings, storage)
    result, media_files = await service.delete_images(
        user_id=current_user.id,
        asset_ids=[asset_id],
        commit=False,
    )
    await session.commit()
    await service.cleanup_image_storage(media_files)
    item = result.items[0]
    return success_response(item, message=item.message)


@router.post(
    "/batch-delete-images",
    response_model=ApiResponse[AssetImageDeleteBatchOut],
)
async def batch_delete_asset_images(
    payload: AssetImageDeleteRequest,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[AssetImageDeleteBatchOut] | JSONResponse:
    endpoint = "POST /assets/batch-delete-images"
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
        service = AssetService(session, settings, storage)
        result, media_files = await service.delete_images(
            user_id=current_user.id,
            asset_ids=payload.asset_ids,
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
        await service.cleanup_image_storage(media_files)
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.delete("/{asset_id}", response_model=ApiResponse[DeleteResult])
async def delete_asset(
    asset_id: uuid.UUID,
    confirm_preserve_references: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[DeleteResult]:
    return success_response(
        await ResourceDeletionService(session, settings, event_bus).delete_one(
            user_id=current_user.id,
            resource_type="ASSET",
            resource_id=asset_id,
            confirm_preserve_references=confirm_preserve_references,
        )
    )


@router.post("/{asset_id}/restore", response_model=ApiResponse[RestoreResult])
async def restore_asset(
    asset_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[RestoreResult]:
    return success_response(
        await ResourceDeletionService(session, settings).restore_one(
            user_id=current_user.id,
            resource_type="ASSET",
            resource_id=asset_id,
        )
    )

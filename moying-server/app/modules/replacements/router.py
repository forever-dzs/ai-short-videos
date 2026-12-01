"""Replacement history HTTP routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, settings_dependency
from app.core.config import Settings
from app.core.idempotency import IdempotencyService, idempotency_key_header
from app.core.pagination import Page, PageParams, page_params
from app.core.response import ApiResponse, success_response
from app.db.models.user import User
from app.db.session import get_db
from app.modules.replacements.schemas import (
    ReplacementDeleteResult,
    ReplacementHistoryItemOut,
    ReplacementRestoreResult,
)
from app.modules.replacements.service import ReplacementHistoryService

router = APIRouter(tags=["Replacement History"])


@router.get(
    "/projects/{project_id}/replacement-history",
    response_model=ApiResponse[Page[ReplacementHistoryItemOut]],
)
async def list_replacement_history(
    project_id: uuid.UUID,
    script_id: uuid.UUID | None = None,
    episode_id: uuid.UUID | None = None,
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[Page[ReplacementHistoryItemOut]]:
    items, total = await ReplacementHistoryService(session, settings).list_history(
        user_id=current_user.id,
        project_id=project_id,
        script_id=script_id,
        episode_id=episode_id,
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
    "/replacement-history/{batch_id}/restore",
    response_model=ApiResponse[ReplacementRestoreResult],
)
async def restore_replacement_history(
    batch_id: uuid.UUID,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[ReplacementRestoreResult] | JSONResponse:
    endpoint = "POST /replacement-history/{batch_id}/restore"
    idempotency = IdempotencyService(session, settings)
    replay = await idempotency.begin(
        user_id=current_user.id,
        endpoint=endpoint,
        key=idempotency_key,
        request_payload={"batch_id": str(batch_id)},
    )
    if replay is not None:
        return JSONResponse(status_code=replay.status_code, content=replay.payload)
    try:
        result = await ReplacementHistoryService(session, settings).restore(
            user_id=current_user.id,
            batch_id=batch_id,
        )
        envelope = success_response(result, message=result.message)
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


@router.delete(
    "/replacement-history/{batch_id}",
    response_model=ApiResponse[ReplacementDeleteResult],
)
async def delete_replacement_history(
    batch_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[ReplacementDeleteResult]:
    result = await ReplacementHistoryService(session, settings).delete_history(
        user_id=current_user.id,
        batch_id=batch_id,
    )
    await session.commit()
    return success_response(result, message=result.message)

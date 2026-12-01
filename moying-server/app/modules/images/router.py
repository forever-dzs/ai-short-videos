"""图片生成路由。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_event_bus, settings_dependency
from app.core.config import Settings
from app.core.idempotency import IdempotencyService, idempotency_key_header
from app.core.response import ApiResponse, success_response
from app.db.models.user import User
from app.db.session import get_db
from app.modules.images.schemas import GenerateAssetImageRequest
from app.modules.images.service import ImageGenerationService
from app.modules.jobs.presenters import job_accepted
from app.modules.jobs.schemas import JobAccepted
from app.realtime.event_bus import RedisEventBus

router = APIRouter(tags=["Images"])


@router.post(
    "/assets/{asset_id}/generate-image",
    response_model=ApiResponse[JobAccepted],
    status_code=status.HTTP_202_ACCEPTED,
)
async def generate_asset_image(
    asset_id: uuid.UUID,
    payload: GenerateAssetImageRequest,
    response: Response,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[JobAccepted] | JSONResponse:
    endpoint = f"POST /assets/{asset_id}/generate-image"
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
        job, event = await ImageGenerationService(
            session,
            settings,
            event_bus,
        ).create_asset_image_job_in_transaction(
            user_id=current_user.id,
            asset_id=asset_id,
            model_config_id=payload.model_config_id,
            prompt=payload.prompt,
            force_new_version=payload.force_new_version,
        )
        envelope = success_response(job_accepted(job), message="任务已受理")
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=202,
            response_payload=envelope.model_dump(mode="json"),
            resource_ids={"job_id": str(job.id), "asset_id": str(asset_id)},
        )
        await session.commit()
        await event_bus.notify(str(job.user_id), event.id)
        response.status_code = 202
        return envelope
    except Exception:
        await session.rollback()
        raise

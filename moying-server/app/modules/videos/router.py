"""视频库、批次、片段和整集视频路由。"""

from __future__ import annotations

import uuid
from typing import Literal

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
from app.core.exceptions import AppError, ResourceNotFound
from app.core.idempotency import IdempotencyService, idempotency_key_header
from app.core.pagination import Page, PageParams, page_params
from app.core.permissions import get_owned_project_or_404
from app.core.response import ApiResponse, success_response
from app.db.models.media import MediaObject
from app.db.models.user import User
from app.db.session import get_db
from app.media.aigc_label_service import AIGCLabelService
from app.media.storage import StorageService
from app.modules.deletions.service import ResourceDeletionService
from app.modules.jobs.presenters import job_accepted
from app.modules.jobs.schemas import JobAccepted
from app.modules.videos.presenters import episode_video_out, segment_out
from app.modules.videos.repository import VideoRepository
from app.modules.videos.schemas import (
    ComposeEpisodeVideoRequest,
    DownloadTicketOut,
    EpisodeVideoLibraryItem,
    EpisodeVideoOut,
    GenerateEpisodeVideoRequest,
    SegmentVideoLibraryItem,
    VideoGenerationBatchOut,
    VideoLibraryItemOut,
    VideoSegmentOut,
)
from app.modules.videos.service import VideoGenerationService
from app.realtime.event_bus import RedisEventBus

router = APIRouter(tags=["Videos"])


@router.get(
    "/projects/{project_id}/videos",
    response_model=ApiResponse[Page[VideoLibraryItemOut]],
)
async def list_project_videos(
    project_id: uuid.UUID,
    script_id: uuid.UUID | None = Query(default=None),
    episode_id: uuid.UUID | None = Query(default=None),
    shot_id: uuid.UUID | None = Query(default=None),
    resource_type: Literal["SEGMENT", "EPISODE_VIDEO"] | None = Query(default=None),
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[Page[VideoLibraryItemOut]]:
    await get_owned_project_or_404(session, current_user.id, project_id)
    rows, total = await VideoRepository(session).video_library(
        user_id=current_user.id,
        project_id=project_id,
        script_id=script_id,
        episode_id=episode_id,
        shot_id=shot_id,
        resource_type=resource_type,
        offset=pagination.offset,
        limit=pagination.page_size,
    )
    items: list[VideoLibraryItemOut] = []
    for kind, row in rows:
        if kind == "SEGMENT":
            items.append(
                SegmentVideoLibraryItem(
                    data=await segment_out(session, row, storage),
                )
            )
        else:
            items.append(
                EpisodeVideoLibraryItem(
                    data=await episode_video_out(session, row, storage),
                )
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
    "/video-library",
    response_model=ApiResponse[Page[VideoLibraryItemOut]],
)
async def list_video_library(
    project_id: uuid.UUID | None = Query(default=None),
    script_id: uuid.UUID | None = Query(default=None),
    episode_id: uuid.UUID | None = Query(default=None),
    shot_id: uuid.UUID | None = Query(default=None),
    resource_type: Literal["SEGMENT", "EPISODE_VIDEO"] | None = Query(default=None),
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[Page[VideoLibraryItemOut]]:
    rows, total = await VideoRepository(session).video_library(
        user_id=current_user.id,
        project_id=project_id,
        script_id=script_id,
        episode_id=episode_id,
        shot_id=shot_id,
        resource_type=resource_type,
        offset=pagination.offset,
        limit=pagination.page_size,
    )
    items: list[VideoLibraryItemOut] = []
    for kind, row in rows:
        if kind == "SEGMENT":
            items.append(
                SegmentVideoLibraryItem(
                    data=await segment_out(session, row, storage),
                )
            )
        else:
            items.append(
                EpisodeVideoLibraryItem(
                    data=await episode_video_out(session, row, storage),
                )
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
    "/episodes/{episode_id}/generate-video",
    response_model=ApiResponse[JobAccepted],
    status_code=status.HTTP_202_ACCEPTED,
)
async def generate_episode_video(
    episode_id: uuid.UUID,
    payload: GenerateEpisodeVideoRequest,
    response: Response,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[JobAccepted] | JSONResponse:
    endpoint = f"POST /episodes/{episode_id}/generate-video"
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
        batch, job, event = await VideoGenerationService(
            session,
            settings,
            event_bus,
        ).create_batch_in_transaction(
            user_id=current_user.id,
            episode_id=episode_id,
            payload=payload,
        )
        envelope = success_response(job_accepted(job), message="任务已受理")
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=202,
            response_payload=envelope.model_dump(mode="json"),
            resource_ids={"job_id": str(job.id), "batch_id": str(batch.id)},
        )
        await session.commit()
        if event is not None:
            await event_bus.notify(str(job.user_id), event.id)
        response.status_code = 202
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.get(
    "/video-batches/{batch_id}",
    response_model=ApiResponse[VideoGenerationBatchOut],
)
async def get_batch(
    batch_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ApiResponse[VideoGenerationBatchOut]:
    repository = VideoRepository(session)
    batch = await repository.get_batch_owned(batch_id, current_user.id)
    if batch is None:
        raise ResourceNotFound("视频批次不存在")
    total, completed = await repository.segment_stats(batch.id)
    return success_response(
        VideoGenerationBatchOut(
            id=batch.id,
            user_id=batch.user_id,
            project_id=batch.project_id,
            episode_id=batch.episode_id,
            source_episode_version_id=batch.source_episode_version_id,
            job_id=batch.job_id,
            retry_of_batch_id=batch.retry_of_batch_id,
            status=batch.status,
            aspect_ratio=batch.input_snapshot.get("aspect_ratio"),
            segment_total=total,
            segment_completed=completed,
            input_snapshot=batch.input_snapshot,
            created_at=batch.created_at,
            updated_at=batch.updated_at,
        )
    )


@router.delete("/video-batches/{batch_id}", response_model=ApiResponse[DeleteResult])
async def delete_batch(
    batch_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[DeleteResult]:
    return success_response(
        await ResourceDeletionService(session, settings, event_bus).delete_one(
            user_id=current_user.id,
            resource_type="VIDEO_GENERATION_BATCH",
            resource_id=batch_id,
        )
    )


@router.post(
    "/video-batches/{batch_id}/restore",
    response_model=ApiResponse[RestoreResult],
)
async def restore_batch(
    batch_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[RestoreResult]:
    return success_response(
        await ResourceDeletionService(session, settings).restore_one(
            user_id=current_user.id,
            resource_type="VIDEO_GENERATION_BATCH",
            resource_id=batch_id,
        )
    )


@router.get(
    "/video-batches/{batch_id}/segments",
    response_model=ApiResponse[Page[VideoSegmentOut]],
)
async def batch_segments(
    batch_id: uuid.UUID,
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[Page[VideoSegmentOut]]:
    repository = VideoRepository(session)
    batch = await repository.get_batch_owned(batch_id, current_user.id)
    if batch is None:
        raise ResourceNotFound("视频批次不存在")
    rows, total = await repository.batch_segments(
        batch.id,
        offset=pagination.offset,
        limit=pagination.page_size,
    )
    return success_response(
        Page(
            items=[await segment_out(session, row, storage) for row in rows],
            total=total,
            page=pagination.page,
            page_size=pagination.page_size,
        )
    )


@router.get("/video-segments/{segment_id}", response_model=ApiResponse[VideoSegmentOut])
async def get_segment(
    segment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[VideoSegmentOut]:
    segment = await VideoRepository(session).get_segment_owned(segment_id, current_user.id)
    if segment is None:
        raise ResourceNotFound("视频片段不存在")
    return success_response(await segment_out(session, segment, storage))


@router.delete("/video-segments/{segment_id}", response_model=ApiResponse[DeleteResult])
async def delete_segment(
    segment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[DeleteResult]:
    return success_response(
        await ResourceDeletionService(session, settings, event_bus).delete_one(
            user_id=current_user.id,
            resource_type="VIDEO_SEGMENT",
            resource_id=segment_id,
        )
    )


@router.post(
    "/video-segments/{segment_id}/restore",
    response_model=ApiResponse[RestoreResult],
)
async def restore_segment(
    segment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[RestoreResult]:
    return success_response(
        await ResourceDeletionService(session, settings).restore_one(
            user_id=current_user.id,
            resource_type="VIDEO_SEGMENT",
            resource_id=segment_id,
        )
    )


@router.get("/videos/{video_id}", response_model=ApiResponse[EpisodeVideoOut])
async def get_episode_video(
    video_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[EpisodeVideoOut]:
    video = await VideoRepository(session).get_episode_video_owned(video_id, current_user.id)
    if video is None:
        raise ResourceNotFound("整集视频不存在")
    return success_response(await episode_video_out(session, video, storage))


@router.get("/videos/{video_id}/download", response_model=ApiResponse[DownloadTicketOut])
async def download_video(
    video_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
) -> ApiResponse[DownloadTicketOut]:
    video = await VideoRepository(session).get_episode_video_owned(video_id, current_user.id)
    if video is None:
        raise ResourceNotFound("整集视频不存在")
    media = await session.get(MediaObject, video.media_object_id) if video.media_object_id else None
    if video.status != "READY":
        raise AppError(409, "RESOURCE_STATE_CONFLICT", "整集视频尚未就绪")
    AIGCLabelService.ensure_downloadable(media)
    signed = storage.presign_download(media.storage_key, filename="video.mp4")
    return success_response(
        DownloadTicketOut(
            download_url=signed.url,
            expires_at=signed.expires_at,
            filename="video.mp4",
            mime_type=media.mime_type,
            size_bytes=media.size_bytes,
        )
    )


@router.delete("/videos/{video_id}", response_model=ApiResponse[DeleteResult])
async def delete_episode_video(
    video_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[DeleteResult]:
    return success_response(
        await ResourceDeletionService(session, settings, event_bus).delete_one(
            user_id=current_user.id,
            resource_type="EPISODE_VIDEO",
            resource_id=video_id,
        )
    )


@router.post("/videos/{video_id}/restore", response_model=ApiResponse[RestoreResult])
async def restore_episode_video(
    video_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[RestoreResult]:
    return success_response(
        await ResourceDeletionService(session, settings).restore_one(
            user_id=current_user.id,
            resource_type="EPISODE_VIDEO",
            resource_id=video_id,
        )
    )


@router.post(
    "/video-batches/{batch_id}/compose",
    response_model=ApiResponse[JobAccepted],
    status_code=status.HTTP_202_ACCEPTED,
)
async def compose_batch(
    batch_id: uuid.UUID,
    payload: ComposeEpisodeVideoRequest,
    response: Response,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[JobAccepted] | JSONResponse:
    endpoint = f"POST /video-batches/{batch_id}/compose"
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
        video, job, event = await VideoGenerationService(
            session,
            settings,
            event_bus,
        ).create_compose_job_in_transaction(
            user_id=current_user.id,
            batch_id=batch_id,
            payload=payload,
        )
        envelope = success_response(job_accepted(job), message="任务已受理")
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=202,
            response_payload=envelope.model_dump(mode="json"),
            resource_ids={"job_id": str(job.id), "episode_video_id": str(video.id)},
        )
        await session.commit()
        await event_bus.notify(str(job.user_id), event.id)
        response.status_code = 202
        return envelope
    except Exception:
        await session.rollback()
        raise

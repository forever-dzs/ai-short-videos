"""视频 API DTO 组装与短时预览地址签发。"""

from __future__ import annotations

from math import gcd

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import AIGCLabelStatus
from app.db.models.episode import Episode
from app.db.models.media import MediaObject
from app.db.models.shot import Shot
from app.db.models.video import EpisodeVideo, VideoGenerationBatch, VideoSegment
from app.media.aigc_label_service import AIGCLabelService
from app.media.storage import StorageService
from app.modules.videos.schemas import EpisodeVideoOut, VideoSegmentOut


def preview_url(
    media: MediaObject | None,
    storage: StorageService,
    *,
    resource_ready: bool,
) -> str | None:
    if not resource_ready or not AIGCLabelService.is_downloadable(media):
        return None
    return storage.presign_download(media.storage_key).url


def label_status(media: MediaObject | None) -> AIGCLabelStatus:
    return AIGCLabelStatus(media.label_status) if media is not None else AIGCLabelStatus.PENDING


async def segment_out(
    session: AsyncSession,
    segment: VideoSegment,
    storage: StorageService,
) -> VideoSegmentOut:
    media = (
        await session.get(MediaObject, segment.media_object_id) if segment.media_object_id else None
    )
    shot = await session.get(Shot, segment.shot_id)
    shot_name = (
        shot.title
        if shot is not None and shot.title
        else f"镜头{shot.shot_no}"
        if shot is not None
        else "镜头"
    )
    return VideoSegmentOut(
        id=segment.id,
        generation_batch_id=segment.generation_batch_id,
        project_id=segment.project_id,
        episode_id=segment.episode_id,
        shot_id=segment.shot_id,
        shot_version_id=segment.shot_version_id,
        segment_no=segment.segment_no,
        name=f"{shot_name} · 片段{segment.segment_no}",
        provider_task_id=segment.provider_task_id,
        media_object_id=segment.media_object_id,
        status=segment.status,
        duration_sec=float(segment.duration_sec) if segment.duration_sec else None,
        aspect_ratio=segment.aspect_ratio,
        label_status=label_status(media),
        preview_url=preview_url(
            media,
            storage,
            resource_ready=segment.status == "SUCCEEDED",
        ),
        thumbnail_url=None,
        created_at=segment.created_at,
        updated_at=segment.updated_at,
    )


async def episode_video_out(
    session: AsyncSession,
    video: EpisodeVideo,
    storage: StorageService,
) -> EpisodeVideoOut:
    media = await session.get(MediaObject, video.media_object_id) if video.media_object_id else None
    episode = await session.get(Episode, video.episode_id)
    sequence = await session.scalar(
        select(func.count())
        .select_from(EpisodeVideo)
        .where(
            EpisodeVideo.episode_id == video.episode_id,
            EpisodeVideo.deleted_at.is_(None),
            EpisodeVideo.created_at <= video.created_at,
        )
    )
    name = f"{episode.episode_no}. {episode.title} 整集视频" if episode is not None else "整集视频"
    if int(sequence or 0) > 1:
        name = f"{name} #{int(sequence or 0)}"
    if video.width and video.height:
        aspect = simplified_ratio(video.width, video.height)
    else:
        aspect = await batch_aspect(session, video.generation_batch_id)
    return EpisodeVideoOut(
        id=video.id,
        project_id=video.project_id,
        episode_id=video.episode_id,
        generation_batch_id=video.generation_batch_id,
        name=name,
        media_object_id=video.media_object_id,
        status=video.status,
        duration_sec=float(video.duration_sec) if video.duration_sec else None,
        width=video.width,
        height=video.height,
        aspect_ratio=aspect or "9:16",
        thumbnail_url=None,
        codec=video.codec,
        label_status=label_status(media),
        downloadable=AIGCLabelService.is_downloadable(media),
        preview_url=preview_url(
            media,
            storage,
            resource_ready=video.status == "READY",
        ),
        created_at=video.created_at,
        updated_at=video.updated_at,
    )


async def batch_aspect(session: AsyncSession, batch_id) -> str | None:
    batch = await session.get(VideoGenerationBatch, batch_id)
    return batch.input_snapshot.get("aspect_ratio") if batch is not None else None


def simplified_ratio(width: int, height: int) -> str:
    divisor = gcd(width, height) or 1
    return f"{width // divisor}:{height // divisor}"

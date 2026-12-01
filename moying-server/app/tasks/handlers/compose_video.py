"""COMPOSE_EPISODE_VIDEO Job Handler。"""

from __future__ import annotations

import asyncio
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import select

from app.core.config import Settings
from app.core.constants import EpisodeVideoStatus, MediaObjectStatus, VideoSegmentStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError, ValidationFailure
from app.db.models.job import Job
from app.db.models.media import MediaObject
from app.db.models.video import EpisodeVideo, VideoSegment
from app.media.aigc_label_service import AIGCLabelService
from app.media.ffmpeg_service import FFmpegService
from app.media.storage import StorageService, build_storage_service
from app.tasks.handlers.registry import BaseJobHandler, JobCancelled, WorkerJobContext
from app.utils.datetime import utc_now


class ComposeEpisodeVideoHandler(BaseJobHandler):
    def __init__(
        self,
        settings: Settings,
        ffmpeg: FFmpegService | None = None,
        storage_factory: Callable[[], StorageService] | None = None,
        labeler=None,
    ) -> None:
        self.settings = settings
        self.ffmpeg = ffmpeg or FFmpegService(settings)
        self.storage_factory = storage_factory or (lambda: build_storage_service(settings))
        self.labeler = labeler

    async def execute(self, job: Job, context: WorkerJobContext) -> dict | None:
        video_id = uuid.UUID(str(job.input_payload["episode_video_id"]))
        episode_video = await context.session.get(EpisodeVideo, video_id)
        if episode_video is None:
            raise RuntimeError("整集视频记录不存在")
        if episode_video.status == EpisodeVideoStatus.READY.value:
            return {
                "episode_video_id": str(episode_video.id),
                "media_object_id": str(episode_video.media_object_id),
            }
        if job.input_payload.get("subtitle_enabled"):
            raise ValidationFailure("当前固定 FFmpeg 模板尚未启用字幕烧录")
        segment_ids = [uuid.UUID(value) for value in job.input_payload["segment_ids"]]
        segments = list(
            (
                await context.session.scalars(
                    select(VideoSegment).where(
                        VideoSegment.id.in_(segment_ids),
                        VideoSegment.deleted_at.is_(None),
                    )
                )
            ).all()
        )
        by_id = {segment.id: segment for segment in segments}
        ordered = [by_id[item] for item in segment_ids if item in by_id]
        if len(ordered) != len(segment_ids):
            raise ValidationFailure("合成片段不完整")
        await context.progress(10, "校验视频片段")
        media_rows = await self._validate_segments(context, episode_video, ordered)
        storage = self.storage_factory()
        temp_root = self.settings.media_temp_dir
        temp_root.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(dir=temp_root, prefix="moying-input-") as temp:
                media_list = [media_rows[item.media_object_id] for item in ordered]
                paths = await self._download_segments(storage, media_list, temp)
                audio_path = await self._download_audio(context, storage, job, temp)
                output = Path(temp) / "episode.mp4"
                width, height = self._resolution(job.input_payload.get("resolution", "1080x1920"))
                await context.progress(35, "FFmpeg 合成")
                probe = await self.ffmpeg.compose(
                    paths,
                    output_path=output,
                    width=width,
                    height=height,
                    frame_rate=int(job.input_payload.get("frame_rate", 30)),
                    audio_path=audio_path,
                )
                await context.check_cancel()
                data = output.read_bytes()
            await context.progress(75, "执行 AIGC 标识")
            episode_video.status = EpisodeVideoStatus.PROCESSING_LABEL.value
            label_result = await AIGCLabelService(
                context.session,
                storage,
                self.labeler,
            ).store_generated_and_label(
                user_id=job.user_id,
                project_id=episode_video.project_id,
                data=data,
                mime_type="video/mp4",
                media_type="EPISODE_VIDEO",
                filename="episode.mp4",
                aigc_label_required=self.settings.aigc_label_required,
                policy_version="v1.2.2-basic",
                label_context={
                    "episode_video_id": str(episode_video.id),
                    "batch_id": str(episode_video.generation_batch_id),
                    "segment_ids": [str(item.id) for item in ordered],
                },
            )
            episode_video.media_object_id = label_result.media.id
            episode_video.duration_sec = probe.duration_sec
            episode_video.width = probe.width
            episode_video.height = probe.height
            episode_video.codec = probe.codec
            if not label_result.succeeded:
                episode_video.status = EpisodeVideoStatus.FAILED.value
                episode_video.downloadable_at = None
                await context.session.flush()
                raise AppError(
                    502,
                    ErrorCode.AIGC_LABEL_FAILED,
                    "整集视频 AIGC 标识失败",
                    retryable=True,
                )
            episode_video.status = EpisodeVideoStatus.READY.value
            episode_video.downloadable_at = utc_now()
            await context.session.flush()
            return {
                "episode_video_id": str(episode_video.id),
                "media_object_id": str(label_result.media.id),
                "duration_sec": probe.duration_sec,
            }
        except JobCancelled:
            await context.session.rollback()
            raise
        except AppError as exc:
            if exc.error_code == ErrorCode.AIGC_LABEL_FAILED:
                raise
            await self._mark_failed(context, video_id)
            raise
        except Exception:
            await self._mark_failed(context, video_id)
            raise

    async def _validate_segments(
        self,
        context: WorkerJobContext,
        episode_video: EpisodeVideo,
        segments: list[VideoSegment],
    ) -> dict[uuid.UUID, MediaObject]:
        media_ids = [item.media_object_id for item in segments if item.media_object_id]
        media_rows = {
            media.id: media
            for media in (
                await context.session.scalars(
                    select(MediaObject).where(MediaObject.id.in_(media_ids))
                )
            ).all()
        }
        if len(media_rows) != len(segments):
            raise ValidationFailure("片段媒体文件不完整")
        for segment in segments:
            if (
                segment.generation_batch_id != episode_video.generation_batch_id
                or segment.episode_id != episode_video.episode_id
                or segment.project_id != episode_video.project_id
                or segment.status != VideoSegmentStatus.SUCCEEDED.value
            ):
                raise ValidationFailure("片段必须属于同一批次且已成功生成")
            media = media_rows.get(segment.media_object_id)
            if media is None or media.status != MediaObjectStatus.READY.value:
                raise ValidationFailure("片段媒体不可用")
            AIGCLabelService.ensure_downloadable(media)
        return media_rows

    async def _download_segments(
        self,
        storage: StorageService,
        media_list: list[MediaObject],
        temp: str,
    ) -> list[Path]:
        paths = []
        for index, media in enumerate(media_list):
            data = await asyncio.to_thread(
                storage.read_bytes,
                media.storage_key,
                max_size_bytes=1024 * 1024 * 500,
            )
            path = Path(temp) / f"{index:04d}.mp4"
            path.write_bytes(data)
            paths.append(path)
        return paths

    async def _download_audio(
        self,
        context: WorkerJobContext,
        storage: StorageService,
        job: Job,
        temp: str,
    ) -> Path | None:
        media_id = job.input_payload.get("audio_media_object_id")
        if not media_id:
            return None
        media = await context.session.get(MediaObject, uuid.UUID(str(media_id)))
        if (
            media is None
            or media.user_id != job.user_id
            or media.project_id != job.project_id
            or media.status != MediaObjectStatus.READY.value
        ):
            raise ValidationFailure("音轨媒体不可用")
        AIGCLabelService.ensure_downloadable(media)
        data = await asyncio.to_thread(
            storage.read_bytes,
            media.storage_key,
            max_size_bytes=1024 * 1024 * 100,
        )
        suffix = Path(media.storage_key).suffix or ".m4a"
        path = Path(temp) / f"audio{suffix}"
        path.write_bytes(data)
        return path

    async def _mark_failed(self, context: WorkerJobContext, video_id: uuid.UUID) -> None:
        await context.session.rollback()
        episode_video = await context.session.get(
            EpisodeVideo,
            video_id,
            populate_existing=True,
        )
        if episode_video is not None:
            episode_video.status = EpisodeVideoStatus.FAILED.value
            episode_video.downloadable_at = None
            await context.session.flush()

    @staticmethod
    def _resolution(value: str) -> tuple[int, int]:
        try:
            width, height = value.lower().split("x", 1)
            parsed = int(width), int(height)
            if parsed[0] <= 0 or parsed[1] <= 0:
                raise ValueError
            return parsed
        except (ValueError, AttributeError) as exc:
            raise ValidationFailure("输出分辨率格式无效") from exc

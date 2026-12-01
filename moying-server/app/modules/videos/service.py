"""视频批次、整集合成和视频库业务规则。"""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.services.model_resolver import resolve_media_model
from app.api.v1.common import DeleteResult, RestoreResult
from app.core.config import Settings
from app.core.constants import (
    DeleteStatus,
    ModelType,
    ProviderTaskStatus,
    RestoreStatus,
)
from app.core.exceptions import ConflictError, ResourceNotFound, ValidationFailure
from app.db.models.asset import Asset, AssetVersion, ShotAssetRelation
from app.db.models.deletion import DeletionBatch
from app.db.models.episode import EpisodeVersion
from app.db.models.job import ProviderTask
from app.db.models.media import MediaObject
from app.db.models.shot import Shot, ShotVersion
from app.db.models.video import EpisodeVideo, VideoGenerationBatch, VideoSegment
from app.media.aigc_label_service import AIGCLabelService
from app.modules.episodes.repository import EpisodeRepository
from app.modules.jobs.service import JobService
from app.modules.preferences.service import UserPreferenceService
from app.modules.videos.repository import VideoRepository
from app.providers.generic_config import (
    GenericVideoConfig,
    ProtocolConfigError,
    parse_protocol_config,
)
from app.realtime.event_bus import RedisEventBus
from app.utils.datetime import ensure_utc, utc_now


class VideoGenerationService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        event_bus: RedisEventBus | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.event_bus = event_bus
        self.episodes = EpisodeRepository(session)
        self.repository = VideoRepository(session)

    async def create_batch_in_transaction(
        self,
        *,
        user_id: uuid.UUID,
        episode_id: uuid.UUID,
        payload,
    ):
        episode = await self.episodes.get_owned(episode_id, user_id, for_update=True)
        if episode is None:
            raise ResourceNotFound("剧集不存在")
        preferences = await UserPreferenceService(self.session).get_or_create(user_id)
        version = await self.session.get(EpisodeVersion, payload.episode_version_id)
        if version is None or version.episode_id != episode.id:
            raise ResourceNotFound("剧集版本不存在")
        model = await resolve_media_model(
            self.session,
            self.settings,
            user_id=user_id,
            model_config_id=payload.model_config_id,
            model_type=ModelType.VIDEO,
        )
        requested_shot_ids = list(dict.fromkeys(payload.shot_ids or []))
        scope_shot_ids = sorted(str(item) for item in requested_shot_ids)
        if not payload.force_new_batch:
            reusable_candidates = list(
                (
                    await self.session.scalars(
                        select(VideoGenerationBatch)
                        .where(
                            VideoGenerationBatch.user_id == user_id,
                            VideoGenerationBatch.episode_id == episode.id,
                            VideoGenerationBatch.source_episode_version_id == version.id,
                            VideoGenerationBatch.deleted_at.is_(None),
                            VideoGenerationBatch.status.in_(["PLANNING", "WAITING_PROVIDER"]),
                        )
                        .order_by(VideoGenerationBatch.created_at.desc())
                        .limit(20)
                    )
                ).all()
            )
            reusable = next(
                (
                    batch
                    for batch in reusable_candidates
                    if sorted(batch.input_snapshot.get("shot_ids", [])) == scope_shot_ids
                ),
                None,
            )
            if reusable is not None and reusable.job_id is not None:
                job = await JobService(self.session, self.settings, self.event_bus).get(
                    reusable.job_id,
                    user_id,
                )
                return reusable, job, None
        custom_video: GenericVideoConfig | None = None
        supported_durations = None
        if getattr(model.adapter, "uses_protocol_config", False):
            try:
                protocol = parse_protocol_config(
                    model.protocol_config,
                    ModelType.VIDEO,
                )
            except ProtocolConfigError as exc:
                raise ValidationFailure(str(exc)) from exc
            custom_video = protocol.video
            if custom_video is None:
                raise ValidationFailure("视频模型缺少异步查询协议")
            supported_durations = custom_video.duration_values() or None
            configured_media_limit = custom_video.max_reference_media
        else:
            supported_durations = model.adapter.video_supported_durations(
                model.model_name,
            )
            configured_media_limit = getattr(
                model.adapter,
                "max_reference_media",
                None,
            )
        reference_media_limit = min(
            self.settings.video_max_reference_media,
            configured_media_limit or self.settings.video_max_reference_media,
        )
        snapshots = await self._shot_snapshots(
            episode.id,
            reference_media_limit,
            shot_ids=requested_shot_ids or None,
            first_frame_asset_version_id=payload.first_frame_asset_version_id,
            last_frame_asset_version_id=payload.last_frame_asset_version_id,
            reference_image_asset_version_ids=payload.reference_image_asset_version_ids,
        )
        if not snapshots:
            raise ValidationFailure("剧集尚无分镜，不能生成视频")
        custom_video: GenericVideoConfig | None = None
        supported_durations = None
        if getattr(model.adapter, "uses_protocol_config", False):
            try:
                protocol = parse_protocol_config(
                    model.protocol_config,
                    ModelType.VIDEO,
                )
            except ProtocolConfigError as exc:
                raise ValidationFailure(str(exc)) from exc
            custom_video = protocol.video
            if custom_video is None:
                raise ValidationFailure("视频模型缺少异步查询协议")
            supported_durations = custom_video.duration_values() or None
        else:
            supported_durations = model.adapter.video_supported_durations(
                model.model_name,
            )
        maximum_duration = (
            custom_video.maximum_duration()
            if custom_video is not None
            else (
                max(supported_durations)
                if supported_durations
                else None
            )
        )
        split_single_shot = False
        if requested_shot_ids and (
            supported_durations is not None or maximum_duration is not None
        ):
            unsupported = [
                shot
                for shot in snapshots
                if (
                    (
                        supported_durations is not None
                        and Decimal(str(shot["duration_sec"]))
                        not in supported_durations
                    )
                    or (
                        maximum_duration is not None
                        and Decimal(str(shot["duration_sec"])) > maximum_duration
                    )
                )
            ]
            if unsupported and not payload.allow_split:
                first = unsupported[0]
                if custom_video is not None:
                    custom_video.validate_duration(
                        Decimal(str(first["duration_sec"])),
                        model.model_name,
                    )
                else:
                    model.adapter.validate_video_duration(
                        model.model_name,
                        Decimal(str(first["duration_sec"])),
                    )
            split_single_shot = bool(unsupported and payload.allow_split)
        model_snapshot = model.snapshot
        price_snapshot = model_snapshot.get("price_snapshot") or {}
        snapshot = {
            "episode_version_id": str(version.id),
            "shot_ids": scope_shot_ids,
            "single_shot": bool(requested_shot_ids),
            "split_single_shot": split_single_shot,
            "aspect_ratio": payload.aspect_ratio,
            "generation_strategy": payload.generation_strategy,
            "prompt_override": payload.prompt_override,
            "shots": snapshots,
            "model_config_snapshot": model_snapshot,
            "segment_strategy": preferences.video_segment_strategy,
            "video_duration_tiers": [
                str(value) for value in self.settings.video_duration_tier_values
            ],
            "supported_video_durations": (
                [str(value) for value in supported_durations]
                if supported_durations is not None
                else None
            ),
            "reference_media_limit": reference_media_limit,
            "price_snapshot": price_snapshot,
            "price_version": price_snapshot.get("price_version"),
        }
        batch = VideoGenerationBatch(
            user_id=user_id,
            project_id=episode.project_id,
            episode_id=episode.id,
            source_episode_version_id=version.id,
            status="PLANNING",
            input_snapshot=snapshot,
        )
        self.session.add(batch)
        await self.session.flush()
        job, event = await JobService(
            self.session,
            self.settings,
            self.event_bus,
        ).create_job_in_transaction(
            user_id=user_id,
            project_id=episode.project_id,
            job_type="VIDEO_GENERATION_BATCH",
            input_payload={
                "batch_id": str(batch.id),
                "episode_id": str(episode.id),
                **snapshot,
            },
        )
        batch.job_id = job.id
        return batch, job, event

    async def create_compose_job_in_transaction(
        self,
        *,
        user_id: uuid.UUID,
        batch_id: uuid.UUID,
        payload,
    ):
        batch = await self.repository.get_batch_owned(batch_id, user_id, for_update=True)
        if batch is None:
            raise ResourceNotFound("视频批次不存在")
        segment_ids = list(payload.segment_ids)
        if len(segment_ids) != len(set(segment_ids)):
            raise ValidationFailure("合成片段不能重复")
        segments = list(
            (
                await self.session.scalars(
                    select(VideoSegment).where(
                        VideoSegment.id.in_(segment_ids),
                        VideoSegment.deleted_at.is_(None),
                    )
                )
            ).all()
        )
        if len(segments) != len(segment_ids):
            raise ValidationFailure("存在不可用片段")
        by_id = {segment.id: segment for segment in segments}
        ordered = [by_id[segment_id] for segment_id in segment_ids]
        media_ids = [segment.media_object_id for segment in ordered if segment.media_object_id]
        media_rows = {
            media.id: media
            for media in (
                await self.session.scalars(select(MediaObject).where(MediaObject.id.in_(media_ids)))
            ).all()
        }
        for segment in ordered:
            if (
                segment.generation_batch_id != batch.id
                or segment.episode_id != batch.episode_id
                or segment.project_id != batch.project_id
                or segment.status != "SUCCEEDED"
                or not segment.media_object_id
            ):
                raise ValidationFailure("片段必须属于同一批次且已成功生成")
            if not AIGCLabelService.is_downloadable(media_rows.get(segment.media_object_id)):
                raise ValidationFailure("片段未通过 AIGC 标识门禁，不能合成")
        await self._validate_optional_media(
            payload.audio_media_object_id,
            user_id=user_id,
            project_id=batch.project_id,
            label="音轨",
        )
        await self._validate_optional_media(
            payload.subtitle_media_object_id,
            user_id=user_id,
            project_id=batch.project_id,
            label="字幕",
        )
        episode_video = EpisodeVideo(
            user_id=user_id,
            project_id=batch.project_id,
            episode_id=batch.episode_id,
            generation_batch_id=batch.id,
            status="COMPOSING",
        )
        self.session.add(episode_video)
        await self.session.flush()
        job, event = await JobService(
            self.session,
            self.settings,
            self.event_bus,
        ).create_job_in_transaction(
            user_id=user_id,
            project_id=batch.project_id,
            job_type="COMPOSE_EPISODE_VIDEO",
            input_payload={
                "batch_id": str(batch.id),
                "episode_video_id": str(episode_video.id),
                "segment_ids": [str(item.id) for item in ordered],
                "resolution": payload.resolution,
                "frame_rate": payload.frame_rate,
                "audio_media_object_id": (
                    str(payload.audio_media_object_id) if payload.audio_media_object_id else None
                ),
                "audio_strategy": payload.audio_strategy,
                "subtitle_enabled": payload.subtitle_enabled,
                "subtitle_media_object_id": (
                    str(payload.subtitle_media_object_id)
                    if payload.subtitle_media_object_id
                    else None
                ),
            },
        )
        return episode_video, job, event

    async def delete_segment(self, segment_id: uuid.UUID, user_id: uuid.UUID) -> DeleteResult:
        segment = await self.repository.get_segment_owned(
            segment_id,
            user_id,
            for_update=True,
        )
        if segment is None:
            raise ResourceNotFound("视频片段不存在")
        now = utc_now()
        batch_id = uuid.uuid4()
        segment.deleted_at = now
        segment.deletion_batch_id = batch_id
        segment.purge_after = now + timedelta(days=self.settings.soft_delete_retention_days)
        if segment.provider_task_id:
            task = await self.session.get(ProviderTask, segment.provider_task_id)
            if task is not None and task.status not in {
                ProviderTaskStatus.SUCCEEDED.value,
                ProviderTaskStatus.FAILED.value,
                ProviderTaskStatus.CANCELLED.value,
            }:
                task.status = ProviderTaskStatus.CANCEL_REQUESTED.value
                task.next_poll_at = None
        await self.session.commit()
        return DeleteResult(
            resource_type="VIDEO_SEGMENT",
            resource_id=segment.id,
            status=DeleteStatus.DELETED,
            message="视频片段已软删除，媒体引用保留至安全清理",
            deletion_batch_id=batch_id,
        )

    async def restore_segment(self, segment_id: uuid.UUID, user_id: uuid.UUID) -> RestoreResult:
        segment = await self.repository.get_segment_owned(
            segment_id,
            user_id,
            include_deleted=True,
            for_update=True,
        )
        if segment is None:
            raise ResourceNotFound("视频片段不存在")
        await self._ensure_restorable(segment.purge_after)
        batch = await self.repository.get_batch_owned(segment.generation_batch_id, user_id)
        if batch is None:
            raise ConflictError("父批次不可用", "RESTORE_CONFLICT")
        deletion_batch_id = segment.deletion_batch_id
        segment.deleted_at = None
        segment.deletion_batch_id = None
        segment.purge_after = None
        await self._mark_deletion_batch_restored(deletion_batch_id, utc_now())
        await self.session.commit()
        return RestoreResult(
            resource_type="VIDEO_SEGMENT",
            resource_id=segment.id,
            status=RestoreStatus.RESTORED,
            restored_at=utc_now(),
            message="视频片段已恢复",
        )

    async def delete_episode_video(
        self,
        video_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> DeleteResult:
        video = await self.repository.get_episode_video_owned(video_id, user_id, for_update=True)
        if video is None:
            raise ResourceNotFound("整集视频不存在")
        now = utc_now()
        batch_id = uuid.uuid4()
        video.deleted_at = now
        video.deleted_by = user_id
        video.deletion_batch_id = batch_id
        video.purge_after = now + timedelta(days=self.settings.soft_delete_retention_days)
        await self.session.commit()
        return DeleteResult(
            resource_type="EPISODE_VIDEO",
            resource_id=video.id,
            status=DeleteStatus.DELETED,
            message="整集视频已软删除，历史媒体引用保留",
            deletion_batch_id=batch_id,
        )

    async def restore_episode_video(
        self,
        video_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> RestoreResult:
        video = await self.repository.get_episode_video_owned(
            video_id,
            user_id,
            include_deleted=True,
            for_update=True,
        )
        if video is None:
            raise ResourceNotFound("整集视频不存在")
        await self._ensure_restorable(video.purge_after)
        batch = await self.repository.get_batch_owned(video.generation_batch_id, user_id)
        if batch is None:
            raise ConflictError("父批次不可用", "RESTORE_CONFLICT")
        deletion_batch_id = video.deletion_batch_id
        video.deleted_at = None
        video.deleted_by = None
        video.deletion_batch_id = None
        video.purge_after = None
        await self._mark_deletion_batch_restored(deletion_batch_id, utc_now())
        await self.session.commit()
        return RestoreResult(
            resource_type="EPISODE_VIDEO",
            resource_id=video.id,
            status=RestoreStatus.RESTORED,
            restored_at=utc_now(),
            message="整集视频已恢复",
        )

    async def restore_batch(
        self,
        batch_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> RestoreResult:
        batch = await self.repository.get_batch_owned(
            batch_id,
            user_id,
            include_deleted=True,
            for_update=True,
        )
        if batch is None:
            raise ResourceNotFound("视频批次不存在")
        await self._ensure_restorable(batch.purge_after)
        episode = await self.episodes.get_owned(batch.episode_id, user_id)
        if episode is None:
            raise ConflictError("父剧集不可用", "RESTORE_CONFLICT")
        deletion_batch_id = batch.deletion_batch_id
        now = utc_now()
        batch.deleted_at = None
        batch.deletion_batch_id = None
        batch.purge_after = None
        await self._mark_deletion_batch_restored(deletion_batch_id, now)
        await self.session.commit()
        return RestoreResult(
            resource_type="VIDEO_GENERATION_BATCH",
            resource_id=batch.id,
            status=RestoreStatus.RESTORED,
            restored_at=now,
            message="视频批次已恢复",
        )

    async def _shot_snapshots(
        self,
        episode_id: uuid.UUID,
        reference_media_limit: int,
        shot_ids: list[uuid.UUID] | None = None,
        first_frame_asset_version_id: uuid.UUID | None = None,
        last_frame_asset_version_id: uuid.UUID | None = None,
        reference_image_asset_version_ids: list[uuid.UUID] | None = None,
    ) -> list[dict]:
        query = select(Shot).where(
            Shot.episode_id == episode_id,
            Shot.deleted_at.is_(None),
        )
        if shot_ids:
            query = query.where(Shot.id.in_(shot_ids))
        shots = list(
            (
                await self.session.scalars(query.order_by(Shot.shot_no.asc()))
            ).all()
        )
        if shot_ids and {shot.id for shot in shots} != set(shot_ids):
            raise ValidationFailure("指定镜头不属于当前剧集或不可用")
        snapshots = []
        for shot in shots:
            version = await self.session.scalar(
                select(ShotVersion).where(
                    ShotVersion.shot_id == shot.id,
                    ShotVersion.version_no == shot.current_version,
                )
            )
            if version is None:
                continue
            asset_rows = (
                await self.session.execute(
                    select(
                        ShotAssetRelation.asset_version_id,
                        Asset.id,
                        AssetVersion.id,
                        Asset.name,
                        Asset.asset_type,
                        Asset.description,
                        AssetVersion.prompt,
                        MediaObject.id,
                    )
                    .join(AssetVersion, AssetVersion.id == ShotAssetRelation.asset_version_id)
                    .join(Asset, Asset.id == AssetVersion.asset_id)
                    .outerjoin(
                        MediaObject,
                        and_(
                            MediaObject.id == AssetVersion.media_object_id,
                            MediaObject.deleted_at.is_(None),
                        ),
                    )
                    .where(
                        ShotAssetRelation.shot_version_id == version.id,
                        ShotAssetRelation.prompt_reference_enabled.is_(True),
                        Asset.deleted_at.is_(None),
                    )
                    .order_by(ShotAssetRelation.created_at.asc(), ShotAssetRelation.id.asc())
                )
            ).all()
            media_ids = [row[7] for row in asset_rows if row[7] is not None]
            media_by_id = {
                row.id: row
                for row in (
                    await self.session.scalars(
                        select(MediaObject).where(MediaObject.id.in_(media_ids))
                    )
                ).all()
            }
            reference_assets = []
            for row in asset_rows:
                media = media_by_id.get(row[7])
                if (
                    len(reference_assets) >= reference_media_limit
                    or not AIGCLabelService.is_downloadable(media)
                ):
                    continue
                reference_assets.append(
                    {
                        "asset_id": str(row[1]),
                        "asset_version_id": str(row[2]),
                        "asset_name": row[3],
                        "asset_type": row[4],
                        "asset_description": row[5],
                        "asset_prompt": row[6],
                        "media_object_id": str(row[7]),
                    }
                )
            explicit_roles = bool(
                first_frame_asset_version_id
                or last_frame_asset_version_id
                or reference_image_asset_version_ids is not None
            )
            if explicit_roles:
                selected_ids = {
                    str(item)
                    for item in (
                        [first_frame_asset_version_id, last_frame_asset_version_id]
                        + (reference_image_asset_version_ids or [])
                    )
                    if item is not None
                }
                available_ids = {
                    str(item["asset_version_id"]) for item in reference_assets
                }
                missing_ids = selected_ids - available_ids
                if missing_ids:
                    raise ValidationFailure(
                        "选择的媒体资产不属于当前镜头或尚无可下载图片",
                        details={"asset_version_ids": sorted(missing_ids)},
                    )
                role_by_id = {
                    str(first_frame_asset_version_id): "first_frame"
                    if first_frame_asset_version_id
                    else None,
                    str(last_frame_asset_version_id): "last_frame"
                    if last_frame_asset_version_id
                    else None,
                }
                role_by_id.pop("None", None)
                for item in reference_image_asset_version_ids or []:
                    role_by_id[str(item)] = "reference_image"
                reference_assets = [
                    {
                        **item,
                        "media_role": role_by_id[str(item["asset_version_id"])],
                    }
                    for item in reference_assets
                    if str(item["asset_version_id"]) in selected_ids
                ]
            else:
                reference_assets = [
                    {**item, "media_role": "reference_image"}
                    for item in reference_assets
                ]
            snapshots.append(
                {
                    "shot_id": str(shot.id),
                    "shot_no": shot.shot_no,
                    "shot_title": shot.title,
                    "shot_version_id": str(version.id),
                    "duration_sec": float(version.duration_sec),
                    "scene_description": version.scene_description,
                    "dialogue": version.dialogue,
                    "camera_movement": version.camera_movement,
                    "shot_size": version.shot_size,
                    "video_prompt": version.video_prompt,
                    "video_prompt_override": version.video_prompt_override,
                    "asset_version_ids": [str(row[0]) for row in asset_rows],
                    "reference_assets": reference_assets,
                }
            )
        return snapshots

    async def _validate_optional_media(
        self,
        media_id: uuid.UUID | None,
        *,
        user_id: uuid.UUID,
        project_id: uuid.UUID,
        label: str,
    ) -> None:
        if media_id is None:
            return
        media = await self.session.scalar(
            select(MediaObject).where(
                MediaObject.id == media_id,
                MediaObject.user_id == user_id,
                MediaObject.project_id == project_id,
                MediaObject.deleted_at.is_(None),
            )
        )
        if media is None:
            raise ResourceNotFound(f"{label}媒体不存在")

    async def _ensure_restorable(self, purge_after) -> None:
        if purge_after is not None and ensure_utc(purge_after) <= utc_now():
            raise ConflictError("资源已超过恢复保留期", "RESTORE_CONFLICT")

    async def _mark_deletion_batch_restored(self, batch_id, restored_at) -> None:
        if batch_id is None:
            return
        deletion_batch = await self.session.get(DeletionBatch, batch_id)
        if deletion_batch is not None:
            deletion_batch.status = "RESTORED"
            deletion_batch.result_payload = {
                **deletion_batch.result_payload,
                "restored_at": restored_at.isoformat(),
            }

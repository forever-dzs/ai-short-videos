"""Soft replacement history for generated downstream data."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.constants import MediaObjectStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import ConflictError, ResourceNotFound
from app.core.permissions import get_owned_project_or_404
from app.db.models.asset import Asset, AssetVersion, ShotAssetRelation
from app.db.models.deletion import DeletionBatch
from app.db.models.episode import Episode, EpisodeVersion
from app.db.models.media import MediaObject
from app.db.models.shot import Shot, ShotVersion
from app.db.models.video import EpisodeVideo, VideoGenerationBatch, VideoSegment
from app.modules.jobs.service import JobService
from app.modules.replacements.helpers import (
    empty_archive_result,
    media_is_referenced,
    replacement_root_name,
)
from app.modules.replacements.schemas import (
    ReplacementDeleteResult,
    ReplacementHistoryItemOut,
    ReplacementKind,
    ReplacementRestoreResult,
)
from app.utils.datetime import ensure_utc, utc_now

REPLACEMENT_REASON = "SYSTEM_REPLACEMENT"
REPLACEMENT_STATUS = "SUPERSEDED"


class ReplacementHistoryService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    async def archive_episode_downstream(
        self,
        *,
        user_id: uuid.UUID,
        episode_ids: list[uuid.UUID],
        source_job_id: uuid.UUID | None,
        kind: ReplacementKind,
        root_resource_id: uuid.UUID,
        now: datetime | None = None,
    ) -> dict[str, int | str | None]:
        if not episode_ids:
            return empty_archive_result()
        episodes = list(
            (
                await self.session.scalars(
                    select(Episode).where(
                        Episode.id.in_(episode_ids),
                        Episode.deleted_at.is_(None),
                    )
                )
            ).all()
        )
        if not episodes:
            return empty_archive_result()

        shots = list(
            (
                await self.session.scalars(
                    select(Shot).where(
                        Shot.episode_id.in_(episode_ids),
                        Shot.deleted_at.is_(None),
                    )
                )
            ).all()
        )
        shot_ids = [shot.id for shot in shots]
        relations = (
            (
                await self.session.execute(
                    select(ShotAssetRelation.shot_id, ShotAssetRelation.asset_id).where(
                        ShotAssetRelation.shot_id.in_(shot_ids)
                    )
                )
            ).all()
            if shot_ids
            else []
        )
        candidate_asset_ids = {asset_id for _shot_id, asset_id in relations}
        externally_used_asset_ids = (
            set(
                (
                    await self.session.scalars(
                        select(ShotAssetRelation.asset_id)
                        .where(
                            ShotAssetRelation.asset_id.in_(candidate_asset_ids),
                            ShotAssetRelation.shot_id.not_in(shot_ids),
                        )
                        .distinct()
                    )
                ).all()
            )
            if candidate_asset_ids
            else set()
        )
        exclusive_asset_ids = candidate_asset_ids - externally_used_asset_ids
        assets = (
            list(
                (
                    await self.session.scalars(
                        select(Asset).where(
                            Asset.id.in_(exclusive_asset_ids),
                            Asset.deleted_at.is_(None),
                        )
                    )
                ).all()
            )
            if exclusive_asset_ids
            else []
        )
        video_batches = list(
            (
                await self.session.scalars(
                    select(VideoGenerationBatch).where(
                        VideoGenerationBatch.episode_id.in_(episode_ids),
                        VideoGenerationBatch.deleted_at.is_(None),
                    )
                )
            ).all()
        )
        video_segments = list(
            (
                await self.session.scalars(
                    select(VideoSegment).where(
                        VideoSegment.episode_id.in_(episode_ids),
                        VideoSegment.deleted_at.is_(None),
                    )
                )
            ).all()
        )
        episode_videos = list(
            (
                await self.session.scalars(
                    select(EpisodeVideo).where(
                        EpisodeVideo.episode_id.in_(episode_ids),
                        EpisodeVideo.deleted_at.is_(None),
                    )
                )
            ).all()
        )
        if kind != "RESET_EPISODES" and not any(
            (shots, assets, video_batches, video_segments, episode_videos)
        ):
            return empty_archive_result()

        current = now or utc_now()
        project_id = episodes[0].project_id
        script_id = episodes[0].script_id
        root_name = await replacement_root_name(
            self.session,
            kind=kind,
            root_resource_id=root_resource_id,
            episodes=episodes,
            script_id=script_id,
        )
        episode_version_ids: dict[uuid.UUID, uuid.UUID] = {}
        for item in episodes:
            episode_version_id = await self.session.scalar(
                select(EpisodeVersion.id).where(
                    EpisodeVersion.episode_id == item.id,
                    EpisodeVersion.version_no == item.current_version,
                )
            )
            if episode_version_id is not None:
                episode_version_ids[item.id] = episode_version_id
        items = (
            [("SHOT", row.id) for row in shots]
            + [("ASSET", row.id) for row in assets]
            + [("VIDEO_GENERATION_BATCH", row.id) for row in video_batches]
            + [("VIDEO_SEGMENT", row.id) for row in video_segments]
            + [("EPISODE_VIDEO", row.id) for row in episode_videos]
        )
        counts = {
            "shot": len(shots),
            "asset": len(assets),
            "video_generation_batch": len(video_batches),
            "video_segment": len(video_segments),
            "episode_video": len(episode_videos),
        }
        batch = DeletionBatch(
            user_id=user_id,
            resource_type=kind,
            resource_id=root_resource_id,
            root_name=root_name,
            reason=REPLACEMENT_REASON,
            source_job_id=source_job_id,
            script_id=script_id,
            episode_id=episodes[0].id if kind == "RESET_STORYBOARD" else None,
            episode_version_id=(
                episode_version_ids.get(episodes[0].id) if kind == "RESET_STORYBOARD" else None
            ),
            project_id=project_id,
            item_counts=counts,
            deleted_by=user_id,
            status=REPLACEMENT_STATUS,
            requested_at=current,
            completed_at=current,
            purge_after=current + timedelta(days=self.settings.soft_delete_retention_days),
            result_payload={
                "kind": kind,
                "source_job_id": str(source_job_id) if source_job_id else None,
                "episode_ids": [str(item) for item in episode_ids],
                "episode_snapshots": [
                    {
                        "episode_id": str(item.id),
                        "title": item.title,
                        "current_version": item.current_version,
                        "target_duration_sec": item.target_duration_sec,
                        "source_script_version_id": (
                            str(item.source_script_version_id)
                            if item.source_script_version_id
                            else None
                        ),
                        "episode_version_id": (
                            str(episode_version_ids[item.id])
                            if item.id in episode_version_ids
                            else None
                        ),
                        "status": item.status,
                    }
                    for item in episodes
                ],
                "items": [
                    {
                        "resource_type": resource_type,
                        "resource_id": str(resource_id),
                        "cascade": False,
                    }
                    for resource_type, resource_id in items
                ],
            },
        )
        self.session.add(batch)
        await self.session.flush()
        if kind == "RESET_EPISODES" and episode_version_ids:
            await self.session.execute(
                update(DeletionBatch)
                .where(
                    DeletionBatch.user_id == user_id,
                    DeletionBatch.reason == REPLACEMENT_REASON,
                    DeletionBatch.status == REPLACEMENT_STATUS,
                    DeletionBatch.resource_type == "RESET_STORYBOARD",
                    DeletionBatch.episode_version_id.in_(set(episode_version_ids.values())),
                    DeletionBatch.parent_batch_id.is_(None),
                    DeletionBatch.id != batch.id,
                )
                .values(parent_batch_id=batch.id)
            )
        values = {
            "deleted_at": current,
            "deletion_batch_id": batch.id,
            "purge_after": batch.purge_after,
        }
        if shots:
            await self.session.execute(
                update(Shot)
                .where(Shot.id.in_([row.id for row in shots]))
                .values(**values, deleted_by=user_id)
            )
        if assets:
            await self.session.execute(
                update(Asset)
                .where(Asset.id.in_([row.id for row in assets]))
                .values(**values, deleted_by=user_id)
            )
        if video_batches:
            await self.session.execute(
                update(VideoGenerationBatch)
                .where(VideoGenerationBatch.id.in_([row.id for row in video_batches]))
                .values(**values)
            )
        if video_segments:
            await self.session.execute(
                update(VideoSegment)
                .where(VideoSegment.id.in_([row.id for row in video_segments]))
                .values(**values)
            )
        if episode_videos:
            await self.session.execute(
                update(EpisodeVideo)
                .where(EpisodeVideo.id.in_([row.id for row in episode_videos]))
                .values(**values, deleted_by=user_id)
            )
        await self.session.flush()
        return {
            "replacement_batch_id": str(batch.id),
            "shots": len(shots),
            "assets": len(assets),
            "video_generation_batches": len(video_batches),
            "video_segments": len(video_segments),
            "episode_videos": len(episode_videos),
        }

    async def list_history(
        self,
        *,
        user_id: uuid.UUID,
        project_id: uuid.UUID,
        script_id: uuid.UUID | None,
        episode_id: uuid.UUID | None,
        offset: int,
        limit: int,
    ) -> tuple[list[ReplacementHistoryItemOut], int]:
        await get_owned_project_or_404(self.session, user_id, project_id)
        filters = [
            DeletionBatch.user_id == user_id,
            DeletionBatch.project_id == project_id,
            DeletionBatch.reason == REPLACEMENT_REASON,
            DeletionBatch.status == REPLACEMENT_STATUS,
        ]
        if script_id is not None:
            filters.append(DeletionBatch.script_id == script_id)
        if episode_id is not None:
            filters.append(DeletionBatch.episode_id == episode_id)
        rows = list(
            (
                await self.session.scalars(
                    select(DeletionBatch)
                    .where(*filters)
                    .order_by(DeletionBatch.requested_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(
            select(func.count()).select_from(DeletionBatch).where(*filters)
        )
        dependent_counts = (
            {
                parent_batch_id: int(count)
                for parent_batch_id, count in (
                    await self.session.execute(
                        select(
                            DeletionBatch.parent_batch_id,
                            func.count(),
                        )
                        .where(DeletionBatch.parent_batch_id.in_([row.id for row in rows]))
                        .group_by(DeletionBatch.parent_batch_id)
                    )
                ).all()
            }
            if rows
            else {}
        )
        now = utc_now()
        items = [
            ReplacementHistoryItemOut(
                batch_id=row.id,
                kind=row.resource_type,
                root_name=row.root_name or "历史版本",
                project_id=project_id,
                script_id=row.script_id,
                episode_id=row.episode_id,
                parent_batch_id=row.parent_batch_id,
                created_at=row.completed_at or row.requested_at,
                purge_after=ensure_utc(row.purge_after) if row.purge_after else None,
                remaining_seconds=(
                    max(
                        0,
                        int((ensure_utc(row.purge_after) - now).total_seconds()),
                    )
                    if row.purge_after
                    else None
                ),
                item_counts=row.item_counts or {},
                source_job_id=row.source_job_id,
                dependent_count=dependent_counts.get(row.id, 0),
                restorable=self._is_restorable(row, now),
                blocked_reason=self._blocked_reason(row, now),
            )
            for row in rows
        ]
        return items, int(total or 0)

    async def restore(
        self,
        *,
        user_id: uuid.UUID,
        batch_id: uuid.UUID,
    ) -> ReplacementRestoreResult:
        batch = await self.session.scalar(
            select(DeletionBatch)
            .where(
                DeletionBatch.id == batch_id,
                DeletionBatch.user_id == user_id,
                DeletionBatch.reason == REPLACEMENT_REASON,
                DeletionBatch.status == REPLACEMENT_STATUS,
            )
            .with_for_update()
        )
        if batch is None:
            raise ResourceNotFound("历史版本不存在")
        if not self._is_restorable(batch, utc_now()):
            raise ConflictError(
                "历史版本已超过保留期",
                ErrorCode.RESTORE_CONFLICT,
            )
        active_jobs = await JobService(
            self.session,
            self.settings,
        ).list_active_for_project(
            user_id=user_id,
            project_id=batch.project_id,
        )
        if active_jobs:
            raise ConflictError(
                "当前有正在进行中的任务，请等待任务完成后执行恢复操作",
                ErrorCode.REPLACEMENT_JOB_ACTIVE,
                retryable=True,
            )
        kind = batch.resource_type
        if kind not in {"RESET_STORYBOARD", "RESET_EPISODES"}:
            raise ConflictError("该历史版本不支持恢复", ErrorCode.RESTORE_CONFLICT)
        if kind == "RESET_STORYBOARD":
            await self._validate_storyboard_episode_version(batch)
        episode_ids = self._batch_episode_ids(batch)
        archived = await self.archive_episode_downstream(
            user_id=user_id,
            episode_ids=episode_ids,
            source_job_id=None,
            kind=kind,
            root_resource_id=batch.resource_id,
        )
        restored = await self._restore_batch_resources(batch)
        if restored == 0:
            raise ConflictError("历史版本数据已被清理", ErrorCode.MEDIA_OBJECT_PURGED)
        batch.status = "RESTORED"
        batch.completed_at = utc_now()
        await self.session.flush()
        archived_batch_id = archived.get("replacement_batch_id")
        return ReplacementRestoreResult(
            restored_batch_id=batch.id,
            archived_current_batch_id=(
                uuid.UUID(str(archived_batch_id)) if archived_batch_id else None
            ),
            message="已恢复历史版本，当前版本已归档",
        )

    async def purge_expired(self, *, limit: int = 100) -> dict[str, int]:
        now = utc_now()
        batches = list(
            (
                await self.session.scalars(
                    select(DeletionBatch)
                    .where(
                        DeletionBatch.reason == REPLACEMENT_REASON,
                        DeletionBatch.status == REPLACEMENT_STATUS,
                        DeletionBatch.purge_after.is_not(None),
                        DeletionBatch.purge_after <= now,
                    )
                    .order_by(DeletionBatch.purge_after.asc())
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            ).all()
        )
        purged = 0
        purged_ids: set[uuid.UUID] = set()
        for batch in batches:
            if batch.id in purged_ids:
                continue
            current = await self.session.get(
                DeletionBatch,
                batch.id,
                populate_existing=True,
            )
            if current is None:
                continue
            tree = await self._replacement_tree(current)
            for item in tree:
                if item.id in purged_ids:
                    continue
                await self._purge_batch(item, now=now)
                purged_ids.add(item.id)
                purged += 1
        return {"replacement_batches": purged}

    async def delete_history(
        self,
        *,
        user_id: uuid.UUID,
        batch_id: uuid.UUID,
    ) -> ReplacementDeleteResult:
        batch = await self.session.scalar(
            select(DeletionBatch)
            .where(
                DeletionBatch.id == batch_id,
                DeletionBatch.user_id == user_id,
                DeletionBatch.reason == REPLACEMENT_REASON,
                DeletionBatch.status == REPLACEMENT_STATUS,
            )
            .with_for_update()
        )
        if batch is None:
            raise ResourceNotFound("历史版本不存在")
        tree = await self._replacement_tree(batch)
        for item in tree:
            await self._purge_batch(item, now=utc_now())
        return ReplacementDeleteResult(
            batch_id=batch_id,
            deleted_batch_count=len(tree),
            message=(
                "历史版本及其依赖版本已永久删除，当前版本不受影响"
                if len(tree) > 1
                else "历史版本已永久删除，当前版本不受影响"
            ),
        )

    async def _restore_batch_resources(self, batch: DeletionBatch) -> int:
        values = {
            "deleted_at": None,
            "deletion_batch_id": None,
            "purge_after": None,
        }
        restored = 0
        for model in (Shot, Asset, EpisodeVideo):
            result = await self.session.execute(
                update(model)
                .where(model.deletion_batch_id == batch.id)
                .values(**values, deleted_by=None)
            )
            restored += int(result.rowcount or 0)
        for model in (VideoGenerationBatch, VideoSegment):
            result = await self.session.execute(
                update(model).where(model.deletion_batch_id == batch.id).values(**values)
            )
            restored += int(result.rowcount or 0)
        if batch.resource_type == "RESET_EPISODES":
            restored += await self._restore_episode_snapshots(batch)
        await self._restore_media_ready(batch.id)
        await self.session.flush()
        return restored

    async def _restore_episode_snapshots(self, batch: DeletionBatch) -> int:
        restored = 0
        for snapshot in (batch.result_payload or {}).get("episode_snapshots") or []:
            if not isinstance(snapshot, dict):
                continue
            try:
                episode_id = uuid.UUID(str(snapshot.get("episode_id") or ""))
                current_version = int(snapshot.get("current_version") or 0)
                target_duration_sec = int(snapshot.get("target_duration_sec") or 0)
            except (TypeError, ValueError):
                continue
            episode = await self.session.get(Episode, episode_id)
            if episode is None or current_version < 1 or target_duration_sec < 1:
                continue
            source_script_version_id = snapshot.get("source_script_version_id")
            episode.title = str(snapshot.get("title") or episode.title)
            episode.current_version = current_version
            episode.target_duration_sec = target_duration_sec
            episode.source_script_version_id = (
                uuid.UUID(str(source_script_version_id)) if source_script_version_id else None
            )
            episode.status = str(snapshot.get("status") or episode.status)
            restored += 1
        return restored

    async def _restore_media_ready(self, batch_id: uuid.UUID) -> None:
        asset_ids = await self._ids(select(Asset.id).where(Asset.deletion_batch_id == batch_id))
        media_ids: set[uuid.UUID] = set()
        if asset_ids:
            media_ids.update(
                await self._ids(
                    select(AssetVersion.media_object_id).where(
                        AssetVersion.asset_id.in_(asset_ids),
                        AssetVersion.media_object_id.is_not(None),
                    )
                )
            )
        media_ids.update(
            await self._ids(
                select(VideoSegment.media_object_id).where(
                    VideoSegment.deletion_batch_id == batch_id,
                    VideoSegment.media_object_id.is_not(None),
                )
            )
        )
        media_ids.update(
            await self._ids(
                select(EpisodeVideo.media_object_id).where(
                    EpisodeVideo.deletion_batch_id == batch_id,
                    EpisodeVideo.media_object_id.is_not(None),
                )
            )
        )
        if media_ids:
            await self.session.execute(
                update(MediaObject)
                .where(
                    MediaObject.id.in_(media_ids),
                    MediaObject.status == MediaObjectStatus.DELETE_PENDING.value,
                )
                .values(status=MediaObjectStatus.READY.value, deleted_at=None)
            )

    async def _replacement_tree(self, batch: DeletionBatch) -> list[DeletionBatch]:
        rows = list(
            (
                await self.session.scalars(
                    select(DeletionBatch).where(
                        DeletionBatch.user_id == batch.user_id,
                        DeletionBatch.reason == REPLACEMENT_REASON,
                        DeletionBatch.project_id == batch.project_id,
                        DeletionBatch.status == REPLACEMENT_STATUS,
                    )
                )
            ).all()
        )
        by_id = {row.id: row for row in rows}
        children: dict[uuid.UUID, list[DeletionBatch]] = {}
        for row in rows:
            if row.parent_batch_id is not None:
                children.setdefault(row.parent_batch_id, []).append(row)
        ordered: list[DeletionBatch] = []
        visited: set[uuid.UUID] = set()

        def visit(item: DeletionBatch) -> None:
            if item.id in visited:
                return
            visited.add(item.id)
            for child in children.get(item.id, []):
                visit(child)
            ordered.append(item)

        root = by_id.get(batch.id, batch)
        visit(root)
        return ordered

    async def _purge_batch(self, batch: DeletionBatch, *, now: datetime) -> None:
        shot_ids = await self._ids(select(Shot.id).where(Shot.deletion_batch_id == batch.id))
        asset_ids = await self._ids(select(Asset.id).where(Asset.deletion_batch_id == batch.id))
        segment_ids = await self._ids(
            select(VideoSegment.id).where(VideoSegment.deletion_batch_id == batch.id)
        )
        video_batch_ids = await self._ids(
            select(VideoGenerationBatch.id).where(
                VideoGenerationBatch.deletion_batch_id == batch.id
            )
        )
        episode_video_ids = await self._ids(
            select(EpisodeVideo.id).where(EpisodeVideo.deletion_batch_id == batch.id)
        )
        media_ids: set[uuid.UUID] = set()
        if asset_ids:
            media_ids.update(
                await self._ids(
                    select(AssetVersion.media_object_id).where(
                        AssetVersion.asset_id.in_(asset_ids),
                        AssetVersion.media_object_id.is_not(None),
                    )
                )
            )
        if segment_ids:
            media_ids.update(
                await self._ids(
                    select(VideoSegment.media_object_id).where(
                        VideoSegment.id.in_(segment_ids),
                        VideoSegment.media_object_id.is_not(None),
                    )
                )
            )
        if episode_video_ids:
            media_ids.update(
                await self._ids(
                    select(EpisodeVideo.media_object_id).where(
                        EpisodeVideo.id.in_(episode_video_ids),
                        EpisodeVideo.media_object_id.is_not(None),
                    )
                )
            )

        if shot_ids:
            await self.session.execute(
                delete(ShotAssetRelation).where(ShotAssetRelation.shot_id.in_(shot_ids))
            )
        if segment_ids:
            await self.session.execute(
                update(VideoSegment)
                .where(
                    or_(
                        VideoSegment.id.in_(segment_ids),
                        VideoSegment.reused_from_segment_id.in_(segment_ids),
                    )
                )
                .values(reused_from_segment_id=None)
            )
            await self.session.execute(delete(VideoSegment).where(VideoSegment.id.in_(segment_ids)))
        if episode_video_ids:
            await self.session.execute(
                delete(EpisodeVideo).where(EpisodeVideo.id.in_(episode_video_ids))
            )
        if video_batch_ids:
            await self.session.execute(
                update(VideoGenerationBatch)
                .where(
                    or_(
                        VideoGenerationBatch.id.in_(video_batch_ids),
                        VideoGenerationBatch.retry_of_batch_id.in_(video_batch_ids),
                    )
                )
                .values(retry_of_batch_id=None)
            )
            await self.session.execute(
                delete(VideoGenerationBatch).where(VideoGenerationBatch.id.in_(video_batch_ids))
            )
        if shot_ids:
            await self.session.execute(delete(ShotVersion).where(ShotVersion.shot_id.in_(shot_ids)))
            await self.session.execute(delete(Shot).where(Shot.id.in_(shot_ids)))
        if asset_ids:
            await self.session.execute(
                delete(AssetVersion).where(AssetVersion.asset_id.in_(asset_ids))
            )
            await self.session.execute(delete(Asset).where(Asset.id.in_(asset_ids)))
        for media_id in media_ids:
            if not await media_is_referenced(self.session, media_id):
                await self.session.execute(
                    update(MediaObject)
                    .where(MediaObject.id == media_id)
                    .values(
                        status=MediaObjectStatus.DELETE_PENDING.value,
                        deleted_at=now,
                    )
                )
        await self.session.execute(delete(DeletionBatch).where(DeletionBatch.id == batch.id))
        await self.session.flush()

    def _batch_episode_ids(self, batch: DeletionBatch) -> list[uuid.UUID]:
        raw_ids = (batch.result_payload or {}).get("episode_ids") or []
        episode_ids: list[uuid.UUID] = []
        for value in raw_ids:
            try:
                episode_ids.append(uuid.UUID(str(value)))
            except (TypeError, ValueError):
                continue
        return episode_ids

    async def _validate_storyboard_episode_version(
        self,
        batch: DeletionBatch,
    ) -> None:
        if batch.episode_id is None or batch.episode_version_id is None:
            raise ConflictError(
                "请先恢复原剧集版本！",
                ErrorCode.REPLACEMENT_VERSION_CONFLICT,
            )
        episode = await self.session.get(Episode, batch.episode_id)
        if episode is None:
            raise ConflictError(
                "请先恢复原剧集版本！",
                ErrorCode.REPLACEMENT_VERSION_CONFLICT,
            )
        current_version_id = await self.session.scalar(
            select(EpisodeVersion.id).where(
                EpisodeVersion.episode_id == episode.id,
                EpisodeVersion.version_no == episode.current_version,
            )
        )
        if current_version_id != batch.episode_version_id:
            raise ConflictError(
                "请先恢复原剧集版本！",
                ErrorCode.REPLACEMENT_VERSION_CONFLICT,
            )

    def _is_restorable(self, batch: DeletionBatch, now: datetime) -> bool:
        if batch.status != REPLACEMENT_STATUS:
            return False
        return batch.purge_after is None or ensure_utc(batch.purge_after) > now

    def _blocked_reason(self, batch: DeletionBatch, now: datetime) -> str | None:
        if not self._is_restorable(batch, now):
            return "历史版本已超过保留期"
        return None

    async def _ids(self, statement) -> set[uuid.UUID]:
        return {value for value in (await self.session.scalars(statement)).all() if value}

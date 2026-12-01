"""视频批次、片段和整集视频的数据访问与归属过滤。"""

from __future__ import annotations

import uuid

from sqlalchemy import func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.episode import Episode
from app.db.models.project import Project
from app.db.models.script import Script
from app.db.models.video import EpisodeVideo, VideoGenerationBatch, VideoSegment


class VideoRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_batch_owned(
        self,
        batch_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        include_deleted: bool = False,
        for_update: bool = False,
    ) -> VideoGenerationBatch | None:
        statement = (
            select(VideoGenerationBatch)
            .join(Project, Project.id == VideoGenerationBatch.project_id)
            .where(
                VideoGenerationBatch.id == batch_id,
                Project.user_id == user_id,
            )
        )
        if not include_deleted:
            statement = statement.where(
                VideoGenerationBatch.deleted_at.is_(None),
                Project.deleted_at.is_(None),
            )
        if for_update:
            statement = statement.with_for_update()
        return await self.session.scalar(statement.execution_options(populate_existing=True))

    async def get_segment_owned(
        self,
        segment_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        include_deleted: bool = False,
        for_update: bool = False,
    ) -> VideoSegment | None:
        statement = (
            select(VideoSegment)
            .join(
                VideoGenerationBatch,
                VideoGenerationBatch.id == VideoSegment.generation_batch_id,
            )
            .join(Project, Project.id == VideoSegment.project_id)
            .where(VideoSegment.id == segment_id, Project.user_id == user_id)
        )
        if not include_deleted:
            statement = statement.where(
                VideoSegment.deleted_at.is_(None),
                VideoGenerationBatch.deleted_at.is_(None),
                Project.deleted_at.is_(None),
            )
        if for_update:
            statement = statement.with_for_update()
        return await self.session.scalar(statement.execution_options(populate_existing=True))

    async def get_episode_video_owned(
        self,
        video_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        include_deleted: bool = False,
        for_update: bool = False,
    ) -> EpisodeVideo | None:
        statement = (
            select(EpisodeVideo)
            .join(Project, Project.id == EpisodeVideo.project_id)
            .where(EpisodeVideo.id == video_id, Project.user_id == user_id)
        )
        if not include_deleted:
            statement = statement.where(
                EpisodeVideo.deleted_at.is_(None),
                Project.deleted_at.is_(None),
            )
        if for_update:
            statement = statement.with_for_update()
        return await self.session.scalar(statement.execution_options(populate_existing=True))

    async def batch_segments(
        self,
        batch_id: uuid.UUID,
        *,
        offset: int,
        limit: int,
        include_deleted: bool = False,
    ) -> tuple[list[VideoSegment], int]:
        filters = [VideoSegment.generation_batch_id == batch_id]
        if not include_deleted:
            filters.append(VideoSegment.deleted_at.is_(None))
        rows = list(
            (
                await self.session.scalars(
                    select(VideoSegment)
                    .where(*filters)
                    .order_by(VideoSegment.segment_no.asc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(
            select(func.count()).select_from(VideoSegment).where(*filters)
        )
        return rows, int(total or 0)

    async def segment_stats(self, batch_id: uuid.UUID) -> tuple[int, int]:
        rows = (
            await self.session.execute(
                select(
                    func.count(VideoSegment.id),
                    func.count(VideoSegment.id).filter(VideoSegment.status == "SUCCEEDED"),
                ).where(
                    VideoSegment.generation_batch_id == batch_id,
                    VideoSegment.deleted_at.is_(None),
                )
            )
        ).one()
        return int(rows[0] or 0), int(rows[1] or 0)

    async def video_library(
        self,
        *,
        user_id: uuid.UUID,
        project_id: uuid.UUID | None,
        script_id: uuid.UUID | None,
        episode_id: uuid.UUID | None,
        shot_id: uuid.UUID | None,
        resource_type: str | None,
        offset: int,
        limit: int,
    ) -> tuple[list[tuple[str, VideoSegment | EpisodeVideo]], int]:
        segment_query = (
            select(
                VideoSegment.id.label("id"),
                literal("SEGMENT").label("resource_type"),
                VideoSegment.created_at.label("created_at"),
            )
            .join(
                VideoGenerationBatch,
                VideoGenerationBatch.id == VideoSegment.generation_batch_id,
            )
            .join(Episode, Episode.id == VideoSegment.episode_id)
            .join(Script, Script.id == Episode.script_id)
            .join(Project, Project.id == VideoSegment.project_id)
            .where(
                Project.user_id == user_id,
                Project.deleted_at.is_(None),
                Script.deleted_at.is_(None),
                Episode.deleted_at.is_(None),
                VideoGenerationBatch.deleted_at.is_(None),
                VideoSegment.deleted_at.is_(None),
                VideoSegment.status == "SUCCEEDED",
                VideoSegment.media_object_id.is_not(None),
            )
        )
        video_query = (
            select(
                EpisodeVideo.id.label("id"),
                literal("EPISODE_VIDEO").label("resource_type"),
                EpisodeVideo.created_at.label("created_at"),
            )
            .join(Episode, Episode.id == EpisodeVideo.episode_id)
            .join(Script, Script.id == Episode.script_id)
            .join(Project, Project.id == EpisodeVideo.project_id)
            .where(
                Project.user_id == user_id,
                Project.deleted_at.is_(None),
                Script.deleted_at.is_(None),
                Episode.deleted_at.is_(None),
                EpisodeVideo.deleted_at.is_(None),
                EpisodeVideo.status == "READY",
                EpisodeVideo.media_object_id.is_not(None),
            )
        )
        if project_id:
            segment_query = segment_query.where(VideoSegment.project_id == project_id)
            video_query = video_query.where(EpisodeVideo.project_id == project_id)
        if script_id:
            segment_query = segment_query.where(Script.id == script_id)
            video_query = video_query.where(Script.id == script_id)
        if episode_id:
            segment_query = segment_query.where(VideoSegment.episode_id == episode_id)
            video_query = video_query.where(EpisodeVideo.episode_id == episode_id)
        if shot_id:
            segment_query = segment_query.where(VideoSegment.shot_id == shot_id)
        statements = []
        if resource_type in {None, "SEGMENT"}:
            statements.append(segment_query)
        if resource_type in {None, "EPISODE_VIDEO"} and shot_id is None:
            statements.append(video_query)
        if not statements:
            return [], 0
        combined = union_all(*statements).subquery()
        total = await self.session.scalar(select(func.count()).select_from(combined))
        rows = (
            await self.session.execute(
                select(combined)
                .order_by(combined.c.created_at.desc(), combined.c.id)
                .offset(offset)
                .limit(limit)
            )
        ).all()
        segment_ids = [row.id for row in rows if row.resource_type == "SEGMENT"]
        video_ids = [row.id for row in rows if row.resource_type == "EPISODE_VIDEO"]
        segments = {
            item.id: item
            for item in (
                await self.session.scalars(
                    select(VideoSegment).where(VideoSegment.id.in_(segment_ids))
                )
            ).all()
        }
        videos = {
            item.id: item
            for item in (
                await self.session.scalars(
                    select(EpisodeVideo).where(EpisodeVideo.id.in_(video_ids))
                )
            ).all()
        }
        items = [
            (
                row.resource_type,
                segments[row.id] if row.resource_type == "SEGMENT" else videos[row.id],
            )
            for row in rows
        ]
        return items, int(total or 0)

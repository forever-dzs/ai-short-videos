"""Episode 数据访问与批量统计。"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.episode import Episode, EpisodeVersion
from app.db.models.project import Project
from app.db.models.script import Script
from app.db.models.shot import Shot
from app.db.models.video import EpisodeVideo, VideoSegment


class EpisodeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_owned(
        self,
        episode_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        include_deleted: bool = False,
        for_update: bool = False,
    ) -> Episode | None:
        stmt = (
            select(Episode)
            .join(Script, Script.id == Episode.script_id)
            .join(Project, Project.id == Episode.project_id)
            .where(Episode.id == episode_id, Project.user_id == user_id)
        )
        if not include_deleted:
            stmt = stmt.where(
                Episode.deleted_at.is_(None),
                Script.deleted_at.is_(None),
                Project.deleted_at.is_(None),
            )
        if for_update:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt.execution_options(populate_existing=True))

    async def list_for_script(
        self,
        script_id: uuid.UUID,
        *,
        offset: int,
        limit: int,
    ) -> tuple[list[Episode], int]:
        filters = [Episode.script_id == script_id, Episode.deleted_at.is_(None)]
        rows = list(
            (
                await self.session.scalars(
                    select(Episode)
                    .where(*filters)
                    .order_by(Episode.episode_no.asc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(select(func.count()).select_from(Episode).where(*filters))
        return rows, int(total or 0)

    async def versions(
        self,
        episode_id: uuid.UUID,
        *,
        offset: int,
        limit: int,
    ) -> tuple[list[EpisodeVersion], int]:
        rows = list(
            (
                await self.session.scalars(
                    select(EpisodeVersion)
                    .where(EpisodeVersion.episode_id == episode_id)
                    .order_by(EpisodeVersion.version_no.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        total = await self.session.scalar(
            select(func.count())
            .select_from(EpisodeVersion)
            .where(EpisodeVersion.episode_id == episode_id)
        )
        return rows, int(total or 0)

    async def current_versions(
        self,
        episode_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, EpisodeVersion]:
        if not episode_ids:
            return {}
        episodes = list(
            (await self.session.scalars(select(Episode).where(Episode.id.in_(episode_ids)))).all()
        )
        pairs = [(episode.id, episode.current_version) for episode in episodes]
        if not pairs:
            return {}
        rows = list(
            (
                await self.session.scalars(
                    select(EpisodeVersion).where(
                        EpisodeVersion.episode_id.in_(episode_ids),
                    )
                )
            ).all()
        )
        lookup = {(row.episode_id, row.version_no): row for row in rows}
        return {
            episode_id: lookup[(episode_id, version_no)]
            for episode_id, version_no in pairs
            if (episode_id, version_no) in lookup
        }

    async def shot_counts(self, episode_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not episode_ids:
            return {}
        rows = (
            await self.session.execute(
                select(Shot.episode_id, func.count(Shot.id))
                .where(Shot.episode_id.in_(episode_ids), Shot.deleted_at.is_(None))
                .group_by(Shot.episode_id)
            )
        ).all()
        return {episode_id: int(total) for episode_id, total in rows}

    async def segment_counts(
        self,
        episode_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, tuple[int, int]]:
        if not episode_ids:
            return {}
        rows = (
            await self.session.execute(
                select(
                    VideoSegment.episode_id,
                    func.count(VideoSegment.id),
                    func.count(VideoSegment.id).filter(VideoSegment.status == "SUCCEEDED"),
                )
                .where(
                    VideoSegment.episode_id.in_(episode_ids),
                    VideoSegment.deleted_at.is_(None),
                )
                .group_by(VideoSegment.episode_id)
            )
        ).all()
        return {episode_id: (int(total), int(done)) for episode_id, total, done in rows}

    async def completed_video_shot_counts(
        self,
        episode_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, int]:
        if not episode_ids:
            return {}
        rows = (
            await self.session.execute(
                select(
                    VideoSegment.episode_id,
                    VideoSegment.shot_id,
                    VideoSegment.generation_batch_id,
                    func.count(VideoSegment.id),
                    func.count(VideoSegment.id).filter(VideoSegment.status == "SUCCEEDED"),
                )
                .where(
                    VideoSegment.episode_id.in_(episode_ids),
                    VideoSegment.deleted_at.is_(None),
                )
                .group_by(
                    VideoSegment.episode_id,
                    VideoSegment.shot_id,
                    VideoSegment.generation_batch_id,
                )
            )
        ).all()
        completed: dict[uuid.UUID, set[uuid.UUID]] = {}
        for episode_id, shot_id, _batch_id, total, done in rows:
            if int(total) == int(done):
                completed.setdefault(episode_id, set()).add(shot_id)
        return {episode_id: len(shot_ids) for episode_id, shot_ids in completed.items()}

    async def episode_video_counts(self, episode_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not episode_ids:
            return {}
        rows = (
            await self.session.execute(
                select(EpisodeVideo.episode_id, func.count(EpisodeVideo.id))
                .where(
                    EpisodeVideo.episode_id.in_(episode_ids),
                    EpisodeVideo.deleted_at.is_(None),
                )
                .group_by(EpisodeVideo.episode_id)
            )
        ).all()
        return {episode_id: int(total) for episode_id, total in rows}

    async def commit(self) -> None:
        await self.session.commit()

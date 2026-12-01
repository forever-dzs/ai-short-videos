"""Shared helpers for replacement history cleanup."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.asset import AssetVersion
from app.db.models.episode import Episode
from app.db.models.media import MediaObject
from app.db.models.novel import Novel
from app.db.models.project import Project
from app.db.models.script import Script
from app.db.models.video import EpisodeVideo, VideoSegment

EMPTY_ARCHIVE_RESULT: dict[str, int | str | None] = {
    "replacement_batch_id": None,
    "shots": 0,
    "assets": 0,
    "video_generation_batches": 0,
    "video_segments": 0,
    "episode_videos": 0,
}


def empty_archive_result() -> dict[str, int | str | None]:
    return dict(EMPTY_ARCHIVE_RESULT)


async def media_is_referenced(
    session: AsyncSession,
    media_id: uuid.UUID,
) -> bool:
    for statement in (
        select(Novel.id).where(Novel.media_object_id == media_id),
        select(AssetVersion.id).where(AssetVersion.media_object_id == media_id),
        select(VideoSegment.id).where(VideoSegment.media_object_id == media_id),
        select(EpisodeVideo.id).where(EpisodeVideo.media_object_id == media_id),
        select(MediaObject.id).where(
            MediaObject.derived_from_media_object_id == media_id
        ),
    ):
        if await session.scalar(statement.limit(1)) is not None:
            return True
    return False


async def replacement_root_name(
    session: AsyncSession,
    *,
    kind: str,
    root_resource_id: uuid.UUID,
    episodes: list[Episode],
    script_id: uuid.UUID,
) -> str:
    if kind == "RESET_STORYBOARD":
        episode = next((item for item in episodes if item.id == root_resource_id), None)
        if episode is not None:
            return f"第 {episode.episode_no:02d} 集 · {episode.title} · 旧分镜"
    script = await session.scalar(select(Script).where(Script.id == script_id))
    if script is not None:
        return f"{script.title} · 旧分集下游"
    project = await session.scalar(
        select(Project).where(Project.id == episodes[0].project_id)
    )
    return f"{project.name if project else '项目'} · 历史版本"

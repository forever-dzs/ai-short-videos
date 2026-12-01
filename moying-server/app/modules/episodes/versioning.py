"""Episode version allocation helpers."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.episode import EpisodeVersion


async def next_episode_version_no(
    session: AsyncSession,
    *,
    episode_id: uuid.UUID,
    current_version: int,
) -> int:
    latest_version = await session.scalar(
        select(func.max(EpisodeVersion.version_no)).where(
            EpisodeVersion.episode_id == episode_id
        )
    )
    return max(int(latest_version or 0), current_version) + 1

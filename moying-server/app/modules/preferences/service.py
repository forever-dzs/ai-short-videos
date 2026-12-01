"""Read and update user generation preferences."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.user import UserPreference
from app.modules.preferences.schemas import UserPreferenceOut, UserPreferenceUpdate


class UserPreferenceService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_or_create(self, user_id: uuid.UUID) -> UserPreference:
        preference = await self.session.scalar(
            select(UserPreference).where(UserPreference.user_id == user_id)
        )
        if preference is None:
            preference = UserPreference(user_id=user_id)
            self.session.add(preference)
            await self.session.flush()
        return preference

    async def get(self, user_id: uuid.UUID) -> UserPreferenceOut:
        preference = await self.get_or_create(user_id)
        return self._out(preference)

    async def update(
        self,
        user_id: uuid.UUID,
        payload: UserPreferenceUpdate,
    ) -> UserPreferenceOut:
        preference = await self.get_or_create(user_id)
        for field, value in payload.model_dump(exclude_none=True).items():
            setattr(preference, field, value)
        await self.session.flush()
        return self._out(preference)

    @staticmethod
    def _out(preference: UserPreference) -> UserPreferenceOut:
        return UserPreferenceOut(
            default_aspect_ratio=preference.default_aspect_ratio,
            default_episode_count=preference.default_episode_count,
            default_episode_duration_sec=preference.default_episode_duration_sec,
            default_shot_duration_sec=preference.default_shot_duration_sec,
            default_duration_strategy=preference.default_duration_strategy,
            script_revision_limit=preference.script_revision_limit,
            episode_split_revision_limit=preference.episode_split_revision_limit,
            storyboard_revision_limit=preference.storyboard_revision_limit,
            analysis_depth=preference.analysis_depth,
            analysis_max_chunks=preference.analysis_max_chunks,
            transient_retry_limit=preference.transient_retry_limit,
            retry_backoff_seconds=preference.retry_backoff_seconds,
            video_segment_strategy=preference.video_segment_strategy,
            asset_image_profile=preference.asset_image_profile,
        )

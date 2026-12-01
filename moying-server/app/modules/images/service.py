"""图片生成 Job 创建。"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.services.model_resolver import resolve_media_model
from app.core.config import Settings
from app.core.constants import AssetStatus, ModelType
from app.core.exceptions import ResourceNotFound
from app.db.models.asset import Asset, AssetVersion
from app.modules.assets.repository import AssetRepository
from app.modules.images.prompt_composer import (
    asset_image_layout,
    compose_asset_image_prompt,
)
from app.modules.jobs.service import JobService
from app.modules.preferences.service import UserPreferenceService
from app.realtime.event_bus import RedisEventBus


class ImageGenerationService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        event_bus: RedisEventBus | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.event_bus = event_bus
        self.assets = AssetRepository(session)

    async def create_asset_image_job_in_transaction(
        self,
        *,
        user_id: uuid.UUID,
        asset_id: uuid.UUID,
        model_config_id: uuid.UUID | None,
        prompt: str | None,
        force_new_version: bool,
    ):
        asset = await self.assets.get_owned(asset_id, user_id, for_update=True)
        if asset is None:
            raise ResourceNotFound("资产不存在")
        preferences = await UserPreferenceService(self.session).get_or_create(user_id)
        model = await resolve_media_model(
            self.session,
            self.settings,
            user_id=user_id,
            model_config_id=model_config_id,
            model_type=ModelType.IMAGE,
        )
        current = (await self.assets.current_versions([asset])).get(asset.id)
        if current is None:
            version_no = 1
            version = AssetVersion(asset_id=asset.id, version_no=version_no)
            self.session.add(version)
        elif not force_new_version and current.media_object_id is None:
            version = current
            version_no = current.version_no
        else:
            version_no = asset.current_version + 1
            version = AssetVersion(asset_id=asset.id, version_no=version_no)
            self.session.add(version)
        base_prompt = self._resolve_base_prompt(asset, current, prompt)
        version.prompt = compose_asset_image_prompt(
            asset_type=asset.asset_type,
            asset_name=asset.name,
            base_prompt=base_prompt,
            profile=preferences.asset_image_profile,
        )
        version.metadata_ = {
            **(version.metadata_ or {}),
            "generation_strategy": "USER_PROMPT",
            "base_prompt": base_prompt,
            "prompt_layout": asset_image_layout(
                asset.asset_type,
                preferences.asset_image_profile,
            ),
            "asset_image_profile": preferences.asset_image_profile,
            "model_config_snapshot": model.snapshot,
        }
        await self.session.flush()
        asset.current_version = max(asset.current_version, version_no)
        asset.status = AssetStatus.GENERATING.value
        job, event = await JobService(
            self.session,
            self.settings,
            self.event_bus,
        ).create_job_in_transaction(
            user_id=user_id,
            project_id=asset.project_id,
            job_type="IMAGE_GENERATION",
            input_payload={
                "asset_id": str(asset.id),
                "asset_version_id": str(version.id),
                "prompt": version.prompt,
                "asset_image_profile": preferences.asset_image_profile,
                "transient_retry_limit": preferences.transient_retry_limit,
                "retry_backoff_seconds": preferences.retry_backoff_seconds,
                "model_config_snapshot": model.snapshot,
            },
        )
        version.generation_job_id = job.id
        return job, event

    @staticmethod
    def _resolve_base_prompt(
        asset: Asset,
        current: AssetVersion | None,
        prompt: str | None,
    ) -> str:
        if prompt and prompt.strip():
            return prompt.strip()
        if current is not None:
            metadata = current.metadata_ or {}
            stored = metadata.get("base_prompt") or metadata.get("visual_prompt")
            if isinstance(stored, str) and stored.strip():
                return stored.strip()
        if asset.description and asset.description.strip():
            return asset.description.strip()
        return asset.name

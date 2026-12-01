"""STORYBOARD_SPLIT Job Handler。"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.ai.prompts.registry import PromptRegistry
from app.ai.services.storyboard_generation import StoryboardGenerationPipeline
from app.core.config import Settings
from app.core.constants import AssetStatus, ShotStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import ConflictError
from app.db.models.asset import Asset, AssetVersion, ShotAssetRelation
from app.db.models.episode import Episode, EpisodeVersion
from app.db.models.job import Job
from app.db.models.shot import Shot, ShotVersion
from app.modules.prompts.service import PromptTemplateService
from app.modules.replacements.service import ReplacementHistoryService
from app.tasks.handlers.registry import BaseJobHandler, JobCancelled, WorkerJobContext
from app.utils.json import canonical_json, sha256_text


class StoryboardSplitHandler(BaseJobHandler):
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def execute(self, job: Job, context: WorkerJobContext) -> dict | None:
        episode_id = uuid.UUID(str(job.input_payload["episode_id"]))
        episode_version_id = uuid.UUID(str(job.input_payload["episode_version_id"]))
        episode = await context.session.get(Episode, episode_id)
        version = await context.session.get(EpisodeVersion, episode_version_id)
        if episode is None or version is None:
            raise RuntimeError("剧集或指定版本不存在")
        existing_shots = list(
            (
                await context.session.scalars(
                    select(Shot)
                    .where(
                        Shot.episode_id == episode.id,
                        Shot.deleted_at.is_(None),
                    )
                    .order_by(Shot.shot_no.asc())
                )
            ).all()
        )
        try:
            await context.progress(10, "读取剧集版本")
            await context.check_cancel()
            snapshot = job.input_payload.get("model_config_snapshot", {})
            model_config_id = snapshot.get("model_config_id")
            prompt_overrides = await PromptTemplateService(
                context.session
            ).freeze_for_job(
                job,
                ("storyboard.writer", "asset.extract"),
            )
            result = await StoryboardGenerationPipeline(
                context.session,
                self.settings,
                prompts=PromptRegistry(prompt_overrides),
            ).generate(
                job=job,
                episode_markdown=version.content_markdown,
                model_config_id=uuid.UUID(model_config_id) if model_config_id else None,
                model_snapshot=snapshot,
                target_duration_sec=int(job.input_payload["target_duration_sec"]),
                default_shot_duration_sec=int(job.input_payload["default_shot_duration_sec"]),
                duration_strategy=str(job.input_payload["duration_strategy"]),
            )
            await context.check_cancel()
            cleared = {
                "shots": 0,
                "assets": 0,
                "video_segments": 0,
                "episode_videos": 0,
            }
            if job.input_payload.get("reset_downstream"):
                await context.progress(75, "清理原分镜下游数据")
                cleared = await ReplacementHistoryService(
                    context.session,
                    self.settings,
                ).archive_episode_downstream(
                    user_id=job.user_id,
                    episode_ids=[episode.id],
                    source_job_id=job.id,
                    kind="RESET_STORYBOARD",
                    root_resource_id=episode.id,
                )
                existing_shots = []
                await context.check_cancel()
            await context.progress(85, "保存分镜与资产关系")
            counts = await self._persist(
                context,
                job=job,
                episode=episode,
                source_version=version,
                result=result,
                existing_shots=existing_shots,
            )
            return {
                "episode_id": str(episode.id),
                "episode_version_id": str(version.id),
                "shot_count": counts["shots"],
                "asset_relation_count": counts["relations"],
                "review_status": result.review.status.value,
                "review_feedback": result.review.feedback,
                "safety": result.safety,
                "cleared_downstream": cleared,
            }
        except JobCancelled:
            await context.session.rollback()
            raise
        except Exception:
            await context.session.rollback()
            raise

    async def _persist(
        self,
        context: WorkerJobContext,
        *,
        job: Job,
        episode: Episode,
        source_version: EpisodeVersion,
        result,
        existing_shots: list[Shot],
    ) -> dict[str, int]:
        existing_by_no = {shot.shot_no: shot for shot in existing_shots}
        if existing_shots and len(existing_shots) != len(result.shots.shots):
            raise ConflictError(
                "重新生成分镜不能静默改变已有分镜数量",
                ErrorCode.RESOURCE_STATE_CONFLICT,
            )
        shot_versions: dict[int, ShotVersion] = {}
        for planned in result.shots.shots:
            shot = existing_by_no.get(planned.shot_no)
            if shot is None:
                shot = Shot(
                    project_id=episode.project_id,
                    episode_id=episode.id,
                    shot_no=planned.shot_no,
                    title=planned.title,
                    status=ShotStatus.READY.value,
                    current_version=1,
                )
                context.session.add(shot)
                await context.session.flush()
                version_no = 1
            else:
                version_no = shot.current_version + 1
                shot.title = planned.title
                shot.current_version = version_no
                shot.status = ShotStatus.READY.value
            content_json = planned.model_dump(mode="json")
            review_status = result.review.status.value
            shot_version = ShotVersion(
                shot_id=shot.id,
                version_no=version_no,
                scene_description=planned.scene_description,
                dialogue=planned.dialogue,
                camera_movement=planned.camera_movement,
                image_prompt=planned.image_prompt,
                video_prompt=planned.video_prompt,
                duration_sec=planned.duration_sec,
                shot_size=planned.shot_size,
                review_status=review_status,
                source_episode_version_id=source_version.id,
                content_hash=sha256_text(canonical_json(content_json)),
                created_by=job.user_id,
            )
            context.session.add(shot_version)
            await context.session.flush()
            shot_versions[planned.shot_no] = shot_version
        relation_count = 0
        for extracted in result.assets.assets:
            asset, asset_version = await self._get_or_create_asset(
                context,
                job=job,
                episode=episode,
                extracted=extracted,
            )
            for shot_no in extracted.shot_nos:
                shot_version = shot_versions[shot_no]
                context.session.add(
                    ShotAssetRelation(
                        shot_id=shot_version.shot_id,
                        shot_version_id=shot_version.id,
                        asset_id=asset.id,
                        asset_version_id=asset_version.id,
                        relation_type=extracted.relation_type,
                        relation_source="SHOT",
                    )
                )
                relation_count += 1
        await context.session.flush()
        return {"shots": len(result.shots.shots), "relations": relation_count}

    @staticmethod
    async def _get_or_create_asset(
        context: WorkerJobContext,
        *,
        job: Job,
        episode: Episode,
        extracted,
    ) -> tuple[Asset, AssetVersion]:
        asset = await context.session.scalar(
            select(Asset)
            .where(
                Asset.project_id == episode.project_id,
                Asset.asset_type == extracted.asset_type.value,
                Asset.name == extracted.name,
                Asset.deleted_at.is_(None),
            )
            .order_by(Asset.created_at.asc())
            .limit(1)
        )
        if asset is None:
            asset = Asset(
                user_id=job.user_id,
                project_id=episode.project_id,
                source_script_id=episode.script_id,
                asset_type=extracted.asset_type.value,
                name=extracted.name,
                description=extracted.description,
                status=AssetStatus.ACTIVE.value,
                current_version=1,
            )
            context.session.add(asset)
            await context.session.flush()
            asset_version = AssetVersion(
                asset_id=asset.id,
                version_no=1,
                prompt=extracted.prompt,
                metadata_={
                    "source": "storyboard_extract",
                    "base_prompt": extracted.prompt,
                },
            )
            context.session.add(asset_version)
            await context.session.flush()
            return asset, asset_version
        version = await context.session.scalar(
            select(AssetVersion).where(
                AssetVersion.asset_id == asset.id,
                AssetVersion.version_no == asset.current_version,
            )
        )
        if version is None:
            version = AssetVersion(
                asset_id=asset.id,
                version_no=asset.current_version,
                prompt=extracted.prompt,
                metadata_={
                    "source": "storyboard_extract",
                    "base_prompt": extracted.prompt,
                },
            )
            context.session.add(version)
            await context.session.flush()
        elif (
            version.media_object_id is None
            and version.metadata_.get("source") == "storyboard_extract"
        ):
            version.prompt = extracted.prompt
            version.metadata_ = {
                **version.metadata_,
                "base_prompt": extracted.prompt,
            }
            if not asset.description:
                asset.description = extracted.description
        return asset, version

"""IMAGE_GENERATION Job Handler。"""

from __future__ import annotations

import asyncio
import uuid

from app.ai.services.model_resolver import resolve_media_model_for_job
from app.core.config import Settings
from app.core.constants import (
    AIGCLabelStatus,
    AssetStatus,
    ModelType,
)
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.db.models.asset import Asset, AssetVersion
from app.db.models.job import Job
from app.db.models.media import MediaObject
from app.media.aigc_label_service import AIGCLabelService
from app.media.storage import build_storage_service
from app.modules.costs.service import CostService
from app.providers.base import ImageRequest
from app.tasks.handlers.registry import BaseJobHandler, JobCancelled, WorkerJobContext


class ImageGenerationHandler(BaseJobHandler):
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def execute(self, job: Job, context: WorkerJobContext) -> dict | None:
        asset_id = uuid.UUID(str(job.input_payload["asset_id"]))
        version_id = uuid.UUID(str(job.input_payload["asset_version_id"]))
        asset = await context.session.get(Asset, asset_id)
        version = await context.session.get(AssetVersion, version_id)
        if asset is None or version is None:
            raise RuntimeError("资产或版本不存在")
        label_failed = False
        try:
            reused = await self._reuse_existing_media(context, asset, version)
            if reused is not None:
                return reused
            await context.progress(20, "调用图片 Provider")
            model_snapshot = job.input_payload.get("model_config_snapshot", {})
            model = await resolve_media_model_for_job(
                context.session,
                self.settings,
                user_id=job.user_id,
                snapshot=model_snapshot,
                model_type=ModelType.IMAGE,
            )
            retry_limit = int(job.input_payload.get("transient_retry_limit", 1))
            retry_backoff = int(job.input_payload.get("retry_backoff_seconds", 15))
            for attempt in range(retry_limit + 1):
                try:
                    result = await model.adapter.generate_image(
                        ImageRequest(
                            provider=model.provider,
                            model_name=model.model_name,
                            api_key=model.api_key,
                            base_url=model.base_url,
                            prompt=version.prompt or asset.description or asset.name,
                            metadata={},
                            protocol_config=getattr(model, "protocol_config", None),
                        )
                    )
                    break
                except AppError as exc:
                    if attempt >= retry_limit or not exc.retryable:
                        raise
                    await asyncio.sleep(retry_backoff * (attempt + 1))
                except (TimeoutError, OSError):
                    if attempt >= retry_limit:
                        raise
                    await asyncio.sleep(retry_backoff * (attempt + 1))
            else:
                raise AppError(
                    502,
                    ErrorCode.PROVIDER_TASK_FAILED,
                    "图片生成在重试后仍未成功",
                )
            await context.check_cancel()
            await context.progress(70, "保存生成图片")
            storage = build_storage_service(self.settings)
            labels = AIGCLabelService(context.session, storage)
            label_result = await labels.store_generated_and_label(
                user_id=job.user_id,
                project_id=job.project_id,
                data=result.content,
                mime_type=result.mime_type,
                media_type="IMAGE",
                filename="generated.png",
                aigc_label_required=self.settings.aigc_label_required,
                policy_version="v1.2.2-basic",
                label_context={
                    "asset_id": str(asset.id),
                    "asset_version_id": str(version.id),
                },
            )
            media = label_result.media
            version.media_object_id = media.id
            version.metadata_ = {
                **version.metadata_,
                "width": 1024,
                "height": 1024,
                "source_media_object_id": (
                    str(media.derived_from_media_object_id)
                    if media.derived_from_media_object_id
                    else str(media.id)
                ),
            }
            await CostService(context.session, self.settings).record_media_call(
                job=job,
                provider=model.provider,
                model_name=model.model_name,
                model_type="IMAGE",
                usage=result.usage,
            )
            label_failed = not label_result.succeeded
            asset.status = AssetStatus.FAILED.value if label_failed else AssetStatus.ACTIVE.value
            await context.session.flush()
            if label_failed:
                raise AppError(
                    502,
                    ErrorCode.AIGC_LABEL_FAILED,
                    "图片 AIGC 标识失败",
                    retryable=True,
                )
            return {
                "asset_id": str(asset.id),
                "asset_version_id": str(version.id),
                "media_object_id": str(media.id),
            }
        except JobCancelled:
            await context.session.rollback()
            raise
        except AppError as exc:
            if exc.error_code == ErrorCode.AIGC_LABEL_FAILED:
                raise
            await context.session.rollback()
            asset = await context.session.get(Asset, asset_id, populate_existing=True)
            if asset:
                asset.status = AssetStatus.FAILED.value
                await context.session.flush()
            raise
        except Exception:
            await context.session.rollback()
            asset = await context.session.get(Asset, asset_id, populate_existing=True)
            if asset:
                asset.status = AssetStatus.FAILED.value
                await context.session.flush()
            raise

    async def _reuse_existing_media(
        self,
        context: WorkerJobContext,
        asset: Asset,
        version: AssetVersion,
    ) -> dict | None:
        if version.media_object_id is None:
            return None
        media = await context.session.get(MediaObject, version.media_object_id)
        if media is None:
            return None
        if AIGCLabelService.is_downloadable(media):
            asset.status = AssetStatus.ACTIVE.value
            await context.session.flush()
            return {
                "asset_id": str(asset.id),
                "asset_version_id": str(version.id),
                "media_object_id": str(media.id),
                "reused": True,
            }
        if media.label_status != AIGCLabelStatus.FAILED.value:
            return None
        storage = build_storage_service(self.settings)
        retried = await AIGCLabelService(context.session, storage).retry_label(media)
        version.media_object_id = retried.media.id
        asset.status = AssetStatus.ACTIVE.value if retried.succeeded else AssetStatus.FAILED.value
        await context.session.flush()
        if not retried.succeeded:
            raise AppError(
                502,
                ErrorCode.AIGC_LABEL_FAILED,
                "图片 AIGC 标识重试失败",
                retryable=True,
            )
        return {
            "asset_id": str(asset.id),
            "asset_version_id": str(version.id),
            "media_object_id": str(retried.media.id),
            "reused": True,
            "label_retried": True,
        }

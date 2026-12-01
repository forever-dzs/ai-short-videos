"""只记录模型调用费用、用量和成本明细。"""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.pricing.catalog import load_price_catalog
from app.core.config import Settings, get_settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError, ResourceNotFound
from app.db.models.cost import CostRecord
from app.db.models.job import Job
from app.db.models.project import Project
from app.modules.costs.repository import CostRepository
from app.modules.costs.schemas import CostCurrencyTotal, CostRecordOut, CostSummaryOut
from app.providers.base import LLMResult, MediaUsage
from app.utils.datetime import utc_day_start, utc_now


class CostService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings | None = None,
    ) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.repository = CostRepository(session)

    async def record_llm_call(
        self,
        *,
        job: Job,
        provider: str,
        model_name: str,
        result: LLMResult,
    ) -> CostRecord | None:
        usage = result.usage
        amount = usage.amount
        currency = usage.currency
        source = usage.source
        price_version = usage.price_version
        if amount is None:
            rule = load_price_catalog(self.settings.model_price_catalog_path).find(
                provider,
                result.model_name,
            )
            if rule is not None:
                input_tokens = Decimal(usage.input_tokens or 0)
                output_tokens = Decimal(usage.output_tokens or 0)
                amount = (
                    input_tokens * rule.input_price_per_million
                    + output_tokens * rule.output_price_per_million
                ) / Decimal("1000000")
                currency = rule.currency
                source = "ESTIMATED"
                price_version = rule.price_version
        if amount is None or not currency or not source:
            return None
        record = CostRecord(
            user_id=job.user_id,
            project_id=job.project_id,
            job_id=job.id,
            provider=provider,
            model_name=model_name,
            model_type="LLM",
            usage_type="tokens",
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            amount=amount,
            currency=currency,
            source=source,
            price_version=price_version,
        )
        self.session.add(record)
        await self.session.flush()
        return record

    async def record_media_call(
        self,
        *,
        job: Job,
        provider_task_id: uuid.UUID | None = None,
        provider: str,
        model_name: str,
        model_type: str,
        usage: MediaUsage,
    ) -> CostRecord | None:
        if usage.amount is None or not usage.currency or not usage.source:
            return None
        usage_type = "image" if model_type == "IMAGE" else "video_seconds"
        record = CostRecord(
            user_id=job.user_id,
            project_id=job.project_id,
            job_id=job.id,
            provider_task_id=provider_task_id,
            provider=provider,
            model_name=model_name,
            model_type=model_type,
            usage_type=usage_type,
            image_count=usage.image_count,
            video_seconds=usage.video_seconds,
            amount=usage.amount,
            currency=usage.currency,
            source=usage.source,
            price_version=usage.price_version,
        )
        self.session.add(record)
        await self.session.flush()
        return record

    async def list(
        self,
        *,
        user_id: uuid.UUID,
        project_id: uuid.UUID | None,
        job_id: uuid.UUID | None,
        model_type: str | None,
        source: str | None,
        from_at,
        to_at,
        offset: int,
        limit: int,
    ) -> tuple[list[CostRecordOut], int]:
        if project_id:
            project = await self.session.scalar(
                select(Project.id).where(
                    Project.id == project_id,
                    Project.user_id == user_id,
                )
            )
            if project is None:
                raise ResourceNotFound("项目不存在")
        if job_id:
            job = await self.session.scalar(
                select(Job.id).where(Job.id == job_id, Job.user_id == user_id)
            )
            if job is None:
                raise ResourceNotFound("任务不存在")
        rows, total = await self.repository.list(
            user_id=user_id,
            project_id=project_id,
            job_id=job_id,
            model_type=model_type,
            source=source,
            from_at=from_at,
            to_at=to_at,
            offset=offset,
            limit=limit,
        )
        return [self._to_out(row) for row in rows], total

    async def summary(
        self,
        *,
        user_id: uuid.UUID,
        range_key: str,
        from_at,
        to_at,
    ) -> CostSummaryOut:
        now = utc_now()
        if range_key == "TODAY":
            start, end = utc_day_start(now), now
        elif range_key == "LAST_7_DAYS":
            start, end = now - timedelta(days=7), now
        elif range_key == "LAST_30_DAYS":
            start, end = now - timedelta(days=30), now
        elif range_key == "CUSTOM":
            if from_at is None or to_at is None:
                raise AppError(
                    422,
                    ErrorCode.VALIDATION_ERROR,
                    "CUSTOM 汇总必须提供 from 和 to",
                )
            start, end = from_at, to_at
        else:
            raise AppError(422, ErrorCode.VALIDATION_ERROR, "无效的成本汇总范围")
        count, rows = await self.repository.summary(
            user_id=user_id,
            from_at=start,
            to_at=end,
        )
        currency: dict[str, dict[str, Decimal]] = {}
        for code, source, amount in rows:
            bucket = currency.setdefault(
                code,
                {
                    "amount": Decimal("0"),
                    "estimated": Decimal("0"),
                    "reported": Decimal("0"),
                },
            )
            value = Decimal(amount or 0)
            bucket["amount"] += value
            if source == "ESTIMATED":
                bucket["estimated"] += value
            else:
                bucket["reported"] += value
        return CostSummaryOut(
            range=range_key,
            from_=start,
            to=end,
            record_count=count,
            by_currency=[
                CostCurrencyTotal(
                    currency=code,
                    amount=values["amount"],
                    estimated_amount=values["estimated"],
                    provider_reported_amount=values["reported"],
                )
                for code, values in sorted(currency.items())
            ],
            updated_at=now,
        )

    @staticmethod
    def _to_out(record: CostRecord) -> CostRecordOut:
        return CostRecordOut(
            id=record.id,
            job_id=record.job_id,
            project_id=record.project_id,
            provider_task_id=record.provider_task_id,
            provider=record.provider,
            model_name=record.model_name,
            model_type=record.model_type,
            usage_type=record.usage_type,
            input_tokens=record.input_tokens,
            output_tokens=record.output_tokens,
            image_count=record.image_count,
            video_seconds=float(record.video_seconds) if record.video_seconds is not None else None,
            amount=record.amount,
            currency=record.currency,
            source=record.source,
            price_version=record.price_version,
            created_at=record.created_at,
        )

"""请求级幂等记录服务。"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Header
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.constants import IdempotencyState
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError, ValidationFailure
from app.db.models.idempotency import IdempotencyRecord
from app.utils.datetime import utc_now
from app.utils.json import hash_json


@dataclass(frozen=True)
class IdempotencyReplay:
    status_code: int
    payload: dict


def idempotency_key_header(
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> str:
    if idempotency_key is None or not idempotency_key.strip():
        raise AppError(
            422,
            ErrorCode.IDEMPOTENCY_KEY_REQUIRED,
            "缺少 Idempotency-Key 请求头",
        )
    value = idempotency_key.strip()
    if len(value) > 128:
        raise ValidationFailure("Idempotency-Key 长度必须在 1～128 字符之间")
    return value


class IdempotencyService:
    """在业务事务内创建记录，业务与幂等快照一起提交。"""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    async def begin(
        self,
        *,
        user_id: uuid.UUID,
        endpoint: str,
        key: str,
        request_payload: dict,
    ) -> IdempotencyRecord | None:
        request_hash = hash_json(request_payload)
        existing = await self._get(user_id, endpoint, key)
        if existing is not None:
            return await self._validate_existing(existing, request_hash)

        record = IdempotencyRecord(
            user_id=user_id,
            endpoint=endpoint,
            idempotency_key=key,
            request_hash=request_hash,
            state=IdempotencyState.IN_PROGRESS.value,
            expires_at=utc_now() + timedelta(hours=self.settings.idempotency_retention_hours),
        )
        try:
            async with self.session.begin_nested():
                self.session.add(record)
                await self.session.flush()
            return None
        except IntegrityError:
            existing = await self._get(user_id, endpoint, key)
            if existing is None:
                raise
            return await self._validate_existing(existing, request_hash)

    async def complete(
        self,
        *,
        user_id: uuid.UUID,
        endpoint: str,
        key: str,
        response_status: int,
        response_payload: dict,
        resource_ids: dict | None = None,
    ) -> None:
        record = await self._get(user_id, endpoint, key)
        if record is None:
            raise RuntimeError("幂等记录不存在")
        record.state = IdempotencyState.COMPLETED.value
        record.response_status = response_status
        record.response_payload = response_payload
        record.resource_ids = resource_ids
        record.completed_at = utc_now()
        await self.session.flush()

    async def fail(
        self,
        *,
        user_id: uuid.UUID,
        endpoint: str,
        key: str,
        response_status: int,
        response_payload: dict,
    ) -> None:
        record = await self._get(user_id, endpoint, key)
        if record is None:
            return
        record.state = IdempotencyState.FAILED.value
        record.response_status = response_status
        record.response_payload = response_payload
        record.completed_at = utc_now()
        await self.session.flush()

    async def _get(
        self,
        user_id: uuid.UUID,
        endpoint: str,
        key: str,
    ) -> IdempotencyRecord | None:
        return await self.session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.user_id == user_id,
                IdempotencyRecord.endpoint == endpoint,
                IdempotencyRecord.idempotency_key == key,
            )
        )

    async def _validate_existing(
        self,
        record: IdempotencyRecord,
        request_hash: str,
    ) -> IdempotencyReplay | None:
        if record.request_hash != request_hash:
            raise AppError(
                409,
                ErrorCode.IDEMPOTENCY_KEY_REUSED,
                "同一 Idempotency-Key 不能用于不同请求体",
            )
        if record.state == IdempotencyState.COMPLETED and record.response_payload is not None:
            return IdempotencyReplay(
                status_code=record.response_status or 200,
                payload=record.response_payload,
            )
        if record.state == IdempotencyState.IN_PROGRESS:
            for _ in range(20):
                await asyncio.sleep(0.05)
                await self.session.refresh(record)
                if record.state == IdempotencyState.COMPLETED and record.response_payload:
                    return IdempotencyReplay(
                        status_code=record.response_status or 200,
                        payload=record.response_payload,
                    )
            raise AppError(
                409,
                ErrorCode.RESOURCE_STATE_CONFLICT,
                "幂等请求仍在处理中",
                retryable=True,
            )
        if record.response_payload is not None:
            return IdempotencyReplay(
                status_code=record.response_status or 500,
                payload=record.response_payload,
            )
        return None

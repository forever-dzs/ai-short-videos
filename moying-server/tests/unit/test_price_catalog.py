"""模型价格目录与估算成本。"""

from __future__ import annotations

import json
import uuid
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.config import Settings
from app.db.models.job import Job
from app.db.models.user import User
from app.modules.costs.service import CostService
from app.providers.base import LLMResult, LLMUsage


@pytest.mark.asyncio
async def test_price_catalog_creates_estimated_cost(session) -> None:
    workdir = Path(".tmp")
    workdir.mkdir(exist_ok=True)
    catalog = workdir / f"prices-{uuid.uuid4()}.json"
    catalog.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "rules": [
                    {
                        "provider": "custom-http",
                        "model_pattern": "priced-*",
                        "currency": "USD",
                        "input_price_per_million": "1.00",
                        "output_price_per_million": "2.00",
                        "price_version": "test-2026-11",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    try:
        user = User(phone="pricing@example.com", password_hash="x")
        session.add(user)
        await session.flush()
        job = Job(
            user_id=user.id,
            job_type="PRICE_TEST",
            input_payload={},
        )
        session.add(job)
        await session.flush()
        service = CostService(
            session,
            Settings(model_price_catalog_path=catalog),
        )
        record = await service.record_llm_call(
            job=job,
            provider="custom-http",
            model_name="priced-model",
            result=LLMResult(
                content={},
                model_name="priced-model",
                usage=LLMUsage(input_tokens=1_000_000, output_tokens=1_000_000),
            ),
        )
        assert record is not None
        assert record.amount == Decimal("3.00000000")
        assert record.currency == "USD"
        assert record.source == "ESTIMATED"
        assert record.price_version == "test-2026-11"
    finally:
        catalog.unlink(missing_ok=True)

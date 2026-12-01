"""PostgreSQL-only concurrency check for per-type default uniqueness."""

from __future__ import annotations

import asyncio
import contextlib
import os
import uuid

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.security import encrypt_secret
from app.db.models.user import ModelConfig, User
from app.modules.model_configs.service import ModelConfigService
from app.providers.registry import build_provider_registry
from app.utils.datetime import utc_now

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_POSTGRES_TESTS") != "1",
    reason="requires explicit PostgreSQL concurrency test opt-in",
)


@pytest.mark.asyncio
async def test_concurrent_default_switch_keeps_single_default() -> None:
    settings = get_settings()
    postgres_url = os.getenv(
        "POSTGRES_TEST_DATABASE_URL",
        "postgresql+asyncpg://moying:moying@localhost:5432/moying",
    )
    engine = create_async_engine(postgres_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    user_id = uuid.uuid4()
    try:
        async with factory() as session:
            user = User(
                id=user_id,
                phone=f"concurrency-{user_id}@example.com",
                password_hash="x",
            )
            session.add(user)
            await session.flush()
            configs = [
                ModelConfig(
                    user_id=user.id,
                    provider="mock",
                    model_type="LLM",
                    model_name=f"mock-{index}",
                    api_key_encrypted=encrypt_secret(f"key-{index}", settings),
                    enabled=False,
                    is_default=False,
                    last_test_status="SUCCEEDED",
                    last_tested_at=utc_now(),
                )
                for index in (1, 2)
            ]
            session.add_all(configs)
            await session.commit()
            config_ids = [config.id for config in configs]

        async def promote(config_id: uuid.UUID) -> None:
            async with factory() as session:
                service = ModelConfigService(
                    session,
                    settings,
                    build_provider_registry(settings),
                )
                from app.modules.model_configs.schemas import ModelConfigUpdate

                await service.update(
                    config_id,
                    user_id,
                    ModelConfigUpdate(is_default=True),
                )

        await asyncio.gather(*(promote(config_id) for config_id in config_ids))

        async with factory() as session:
            defaults = list(
                (
                    await session.scalars(
                        select(ModelConfig).where(
                            ModelConfig.user_id == user_id,
                            ModelConfig.model_type == "LLM",
                            ModelConfig.deleted_at.is_(None),
                            ModelConfig.is_default.is_(True),
                        )
                    )
                ).all()
            )
            assert len(defaults) == 1
    finally:
        with contextlib.suppress(Exception):
            async with factory() as session:
                await session.execute(delete(ModelConfig).where(ModelConfig.user_id == user_id))
                await session.execute(delete(User).where(User.id == user_id))
                await session.commit()
        await engine.dispose()

"""New-job config rules and immutable execution snapshots."""

from __future__ import annotations

import uuid

import pytest

from app.ai.services.model_resolver import (
    resolve_llm_config,
    resolve_llm_config_for_job,
)
from app.core.config import get_settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.core.security import encrypt_secret
from app.db.models.user import ModelConfig, User
from app.utils.datetime import utc_now


async def _seed_user(session) -> User:
    user = User(
        phone=f"snapshot-{uuid.uuid4()}@example.com",
        password_hash="x",
    )
    session.add(user)
    await session.flush()
    return user


@pytest.mark.asyncio
async def test_no_default_config_returns_model_config_required(session) -> None:
    user = await _seed_user(session)
    await session.commit()

    with pytest.raises(AppError) as error:
        await resolve_llm_config(
            session,
            get_settings(),
            user_id=user.id,
            model_config_id=None,
        )
    assert error.value.error_code == ErrorCode.MODEL_CONFIG_REQUIRED
    assert error.value.details == {"model_type": "LLM"}


@pytest.mark.asyncio
async def test_untested_default_config_is_rejected_for_new_job(session) -> None:
    user = await _seed_user(session)
    config = ModelConfig(
        user_id=user.id,
        provider="mock",
        model_type="LLM",
        model_name="mock-chat",
        api_key_encrypted=encrypt_secret("secret", get_settings()),
        enabled=True,
        is_default=True,
    )
    session.add(config)
    await session.commit()

    with pytest.raises(AppError) as error:
        await resolve_llm_config(
            session,
            get_settings(),
            user_id=user.id,
            model_config_id=None,
        )
    assert error.value.error_code == ErrorCode.MODEL_CONFIG_INVALID
    assert error.value.details["reason"] == "TEST_REQUIRED"


@pytest.mark.asyncio
async def test_old_job_uses_frozen_identity_after_config_change_and_disable(session) -> None:
    user = await _seed_user(session)
    config = ModelConfig(
        user_id=user.id,
        provider="mock",
        model_type="LLM",
        model_name="snapshot-model",
        base_url=None,
        api_key_encrypted=encrypt_secret("old-secret", get_settings()),
        enabled=True,
        is_default=True,
        last_test_status="SUCCEEDED",
        last_tested_at=utc_now(),
    )
    session.add(config)
    await session.commit()

    created = await resolve_llm_config(
        session,
        get_settings(),
        user_id=user.id,
        model_config_id=None,
    )
    snapshot = created.snapshot
    assert snapshot["snapshot_version"] == "1.0"
    assert snapshot["provider"] == "mock"
    assert snapshot["model_name"] == "snapshot-model"
    assert "api_key_encrypted" not in snapshot
    assert "api_key" not in snapshot

    config.provider = "custom-http"
    config.model_name = "changed-model"
    config.base_url = None
    config.api_key_encrypted = encrypt_secret("new-secret", get_settings())
    config.enabled = False
    config.deleted_at = utc_now()
    await session.commit()

    restored = await resolve_llm_config_for_job(
        session,
        get_settings(),
        user_id=user.id,
        snapshot=snapshot,
    )
    assert restored.provider == "mock"
    assert restored.model_name == "snapshot-model"
    assert restored.base_url is None
    assert restored.api_key == "new-secret"


@pytest.mark.asyncio
async def test_capability_version_change_rejects_old_job(session) -> None:
    user = await _seed_user(session)
    config = ModelConfig(
        user_id=user.id,
        provider="mock",
        model_type="LLM",
        model_name="mock-chat",
        api_key_encrypted=encrypt_secret("secret", get_settings()),
        enabled=True,
        last_test_status="SUCCEEDED",
        last_tested_at=utc_now(),
    )
    session.add(config)
    await session.commit()
    snapshot = {
        "snapshot_version": "1.0",
        "model_config_id": str(config.id),
        "provider": "mock",
        "capability_version": "outdated-capability",
        "model_type": "LLM",
        "model_name": "mock-chat",
        "base_url": None,
    }

    with pytest.raises(AppError) as error:
        await resolve_llm_config_for_job(
            session,
            get_settings(),
            user_id=user.id,
            snapshot=snapshot,
        )
    assert error.value.error_code == ErrorCode.MODEL_CONFIG_INVALID


@pytest.mark.asyncio
async def test_custom_protocol_is_frozen_in_job_snapshot(session, monkeypatch) -> None:
    async def skip_url_validation(*_args, **_kwargs):
        return None

    monkeypatch.setattr(
        "app.ai.services.model_resolver.validate_protocol_urls",
        skip_url_validation,
    )
    user = await _seed_user(session)
    protocol = {
        "schema_version": "1.0",
        "endpoint_url": "https://api.example.com/v1/chat/completions",
        "request_template": {
            "model": "{{model_name}}",
            "messages": "{{messages}}",
        },
        "response_mapping": {"content_path": "choices.0.message.content"},
    }
    config = ModelConfig(
        user_id=user.id,
        provider="custom-http",
        model_type="LLM",
        model_name="custom-llm",
        base_url=None,
        protocol_config=protocol,
        api_key_encrypted=encrypt_secret("secret", get_settings()),
        enabled=True,
        is_default=True,
        last_test_status="SUCCEEDED",
        last_tested_at=utc_now(),
    )
    session.add(config)
    await session.commit()

    resolved = await resolve_llm_config(
        session,
        get_settings(),
        user_id=user.id,
        model_config_id=None,
    )
    assert resolved.snapshot["protocol_config"] == protocol

    config.protocol_config = {**protocol, "headers": {"X-Changed": "yes"}}
    await session.commit()
    restored = await resolve_llm_config_for_job(
        session,
        get_settings(),
        user_id=user.id,
        snapshot=resolved.snapshot,
    )
    assert restored.protocol_config == protocol

"""Atomic test-and-save model configuration behavior."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.db.models.user import ModelConfig
from app.providers.base import ProviderTestOutcome
from tests.conftest import create_ready_model_config, register_and_login


def _custom_protocol() -> dict:
    return {
        "schema_version": "1.0",
        "endpoint_url": "https://api.example.com/v1/chat/completions",
        "method": "POST",
        "request_template": {
            "model": "{{model_name}}",
            "messages": "{{messages}}",
        },
        "response_mapping": {
            "content_path": "choices.0.message.content",
        },
    }


@pytest.mark.asyncio
async def test_atomic_create_failure_does_not_persist(client, session) -> None:
    login = await register_and_login(client, "atomic-fail@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    response = await client.post(
        "/api/v1/model-configs/test-and-create",
        headers=headers,
        json={
            "provider": "mock",
            "model_type": "LLM",
            "model_name": "fail",
            "base_url": None,
            "api_key": "secret-key",
            "enabled": False,
            "is_default": False,
        },
    )

    assert response.status_code == 422
    assert response.json()["data"]["error_code"] == "MODEL_CONFIG_INVALID"
    count = await session.scalar(select(func.count()).select_from(ModelConfig))
    assert count == 0


@pytest.mark.asyncio
async def test_atomic_create_success_persists_tested_config(client, session) -> None:
    login = await register_and_login(client, "atomic-success@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    response = await client.post(
        "/api/v1/model-configs/test-and-create",
        headers=headers,
        json={
            "provider": "mock",
            "model_type": "LLM",
            "model_name": "mock-chat",
            "base_url": None,
            "api_key": "secret-key",
            "enabled": True,
            "is_default": False,
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()["data"]
    assert body["last_test_status"] == "SUCCEEDED"
    assert body["enabled"] is True
    row = await session.scalar(
        select(ModelConfig).where(ModelConfig.id == uuid.UUID(body["id"]))
    )
    assert row is not None
    assert row.last_test_status == "SUCCEEDED"


@pytest.mark.asyncio
async def test_atomic_update_failure_preserves_existing_values(client) -> None:
    login = await register_and_login(client, "atomic-update-fail@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    config = await create_ready_model_config(
        client,
        headers,
        model_name="mock-chat",
        api_key="old-key",
    )

    response = await client.put(
        f"/api/v1/model-configs/{config['id']}/test-and-update",
        headers=headers,
        json={
            "model_name": "fail",
            "api_key": "new-key",
            "enabled": False,
        },
    )

    assert response.status_code == 422
    unchanged = await client.get(
        f"/api/v1/model-configs/{config['id']}",
        headers=headers,
    )
    body = unchanged.json()["data"]
    assert body["model_name"] == "mock-chat"
    assert body["api_key_masked"] == "****-key"
    assert body["enabled"] is True
    assert body["is_default"] is True


@pytest.mark.asyncio
async def test_atomic_custom_http_create_and_update_persist_protocol(
    client,
    monkeypatch,
) -> None:
    async def successful_test(_self, _request):
        return ProviderTestOutcome(succeeded=True, latency_ms=8)

    async def skip_url_validation(*_args, **_kwargs):
        return None

    monkeypatch.setattr(
        "app.providers.custom_http.CustomHttpProviderAdapter.test_connection",
        successful_test,
    )
    monkeypatch.setattr(
        "app.modules.model_configs.service.validate_protocol_urls",
        skip_url_validation,
    )
    login = await register_and_login(client, "atomic-custom@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    created = await client.post(
        "/api/v1/model-configs/test-and-create",
        headers=headers,
        json={
            "provider": "custom-http",
            "model_type": "LLM",
            "model_name": "custom-llm",
            "base_url": None,
            "api_key": "secret-key",
            "enabled": False,
            "is_default": False,
            "protocol_config": _custom_protocol(),
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()["data"]
    assert body["base_url"] is None
    assert body["protocol_config"]["endpoint_url"].endswith("/chat/completions")
    assert body["last_test_status"] == "SUCCEEDED"

    updated_protocol = _custom_protocol()
    updated_protocol["headers"] = {"X-Tenant": "demo"}
    updated = await client.put(
        f"/api/v1/model-configs/{body['id']}/test-and-update",
        headers=headers,
        json={"protocol_config": updated_protocol},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["protocol_config"]["headers"] == {
        "X-Tenant": "demo"
    }


@pytest.mark.asyncio
async def test_custom_protocol_requires_type_specific_mapping(client, monkeypatch) -> None:
    async def skip_url_validation(*_args, **_kwargs):
        return None

    monkeypatch.setattr(
        "app.modules.model_configs.service.validate_protocol_urls",
        skip_url_validation,
    )
    login = await register_and_login(client, "atomic-invalid-protocol@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    protocol = _custom_protocol()
    protocol["response_mapping"] = {}

    response = await client.post(
        "/api/v1/model-configs/test-and-create",
        headers=headers,
        json={
            "provider": "custom-http",
            "model_type": "LLM",
            "model_name": "custom-llm",
            "base_url": None,
            "api_key": "secret-key",
            "enabled": False,
            "is_default": False,
            "protocol_config": protocol,
        },
    )
    assert response.status_code == 422
    assert response.json()["data"]["error_code"] == "MODEL_CONFIG_INVALID"

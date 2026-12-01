"""ModelConfig API, encryption, defaults, capability checks, and isolation."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import decrypt_secret
from app.db.models.user import ModelConfig
from tests.conftest import create_ready_model_config, register_and_login


@pytest.mark.asyncio
async def test_model_config_crud_encryption_test_and_default(client, session) -> None:
    login = await register_and_login(client)
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    created = await client.post(
        "/api/v1/model-configs",
        headers=headers,
        json={
            "provider": "mock",
            "model_type": "LLM",
            "model_name": "mock-chat",
            "base_url": None,
            "api_key": "sk-plain-secret",
            "enabled": True,
            "is_default": False,
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()["data"]
    assert "api_key" not in body
    assert body["api_key_masked"] == "****cret"
    assert body["enabled"] is False
    config_id = body["id"]

    row = await session.scalar(select(ModelConfig).where(ModelConfig.id == uuid.UUID(config_id)))
    assert row is not None
    assert row.api_key_encrypted != "sk-plain-secret"
    assert decrypt_secret(row.api_key_encrypted, get_settings()) == "sk-plain-secret"

    tested = await client.post(
        f"/api/v1/model-configs/{config_id}/test",
        headers=headers,
    )
    assert tested.status_code == 200, tested.text
    assert tested.json()["data"]["status"] == "SUCCEEDED"

    promoted = await client.put(
        f"/api/v1/model-configs/{config_id}",
        headers=headers,
        json={"is_default": True},
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["data"]["is_default"] is True

    listed = await client.get("/api/v1/model-configs", headers=headers)
    assert listed.status_code == 200
    payload = listed.json()["data"]
    assert {"items", "total", "page", "page_size"}.issubset(payload)
    assert payload["total"] == 1
    assert payload["items"][0]["id"] == config_id

    deleted = await client.delete(f"/api/v1/model-configs/{config_id}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["data"]["status"] == "DELETED"


@pytest.mark.asyncio
async def test_model_config_user_isolation_for_mutations(client) -> None:
    first = await register_and_login(client, "first@example.com")
    first_headers = {"Authorization": f"Bearer {first['access_token']}"}
    config = await create_ready_model_config(
        client,
        first_headers,
        model_type="IMAGE",
        model_name="mock-image",
        is_default=False,
    )

    client.cookies.clear()
    second = await register_and_login(client, "second@example.com")
    second_headers = {"Authorization": f"Bearer {second['access_token']}"}
    for method, suffix in (
        ("GET", ""),
        ("PUT", ""),
        ("DELETE", ""),
        ("POST", "/test"),
    ):
        response = await client.request(
            method,
            f"/api/v1/model-configs/{config['id']}{suffix}",
            headers=second_headers,
            json={"model_name": "attempted-change"} if method == "PUT" else None,
        )
        assert response.status_code == 404


@pytest.mark.asyncio
async def test_model_config_default_switch_and_connection_change(client) -> None:
    login = await register_and_login(client, "defaults@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    first = await create_ready_model_config(
        client,
        headers,
        model_type="VIDEO",
        model_name="video-a",
        base_url="https://example.com/v1",
        api_key="key-a",
    )
    second = await create_ready_model_config(
        client,
        headers,
        model_type="VIDEO",
        model_name="video-b",
        api_key="key-b",
    )

    first_after = await client.get(
        f"/api/v1/model-configs/{first['id']}",
        headers=headers,
    )
    assert first_after.json()["data"]["is_default"] is False
    assert first_after.json()["data"]["enabled"] is False
    assert second["is_default"] is True
    assert second["enabled"] is True

    updated = await client.put(
        f"/api/v1/model-configs/{first['id']}",
        headers=headers,
        json={"base_url": None, "api_key": ""},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()["data"]
    assert body["base_url"] is None
    assert body["api_key_masked"] == "****ey-a"
    assert body["last_test_status"] is None
    assert body["is_default"] is False
    assert body["enabled"] is False


@pytest.mark.asyncio
async def test_model_config_rejects_unknown_provider_and_untested_default(client) -> None:
    login = await register_and_login(client, "validation@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    base_payload = {
        "provider": "unknown-provider",
        "model_type": "LLM",
        "model_name": "custom-model",
        "base_url": None,
        "api_key": "secret-key",
        "enabled": True,
        "is_default": False,
    }
    unsupported = await client.post(
        "/api/v1/model-configs",
        headers=headers,
        json=base_payload,
    )
    assert unsupported.status_code == 422
    assert unsupported.json()["data"]["error_code"] == "UNSUPPORTED_PROVIDER"

    untested_default = await client.post(
        "/api/v1/model-configs",
        headers=headers,
        json={**base_payload, "provider": "mock", "is_default": True},
    )
    assert untested_default.status_code == 422
    assert untested_default.json()["data"]["error_code"] == "MODEL_CONFIG_INVALID"


@pytest.mark.asyncio
async def test_reentering_same_key_does_not_invalidate_default(client) -> None:
    login = await register_and_login(client, "same-key@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    config = await create_ready_model_config(
        client,
        headers,
        api_key="same-key",
    )

    unchanged = await client.put(
        f"/api/v1/model-configs/{config['id']}",
        headers=headers,
        json={"api_key": "same-key"},
    )
    assert unchanged.status_code == 200, unchanged.text
    assert unchanged.json()["data"]["last_test_status"] == "SUCCEEDED"
    assert unchanged.json()["data"]["is_default"] is True
    assert unchanged.json()["data"]["enabled"] is True

    changed = await client.put(
        f"/api/v1/model-configs/{config['id']}",
        headers=headers,
        json={"api_key": "different-key"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"]["last_test_status"] is None
    assert changed.json()["data"]["is_default"] is False
    assert changed.json()["data"]["enabled"] is False


@pytest.mark.asyncio
async def test_draft_connection_test_does_not_persist_config(client) -> None:
    login = await register_and_login(client, "draft-test@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    tested = await client.post(
        "/api/v1/model-configs/test-draft",
        headers=headers,
        json={
            "model_config_id": None,
            "provider": "mock",
            "model_type": "LLM",
            "model_name": "draft-model",
            "base_url": "https://example.com/v1",
            "api_key": "draft-key",
        },
    )
    assert tested.status_code == 200, tested.text
    assert tested.json()["data"]["status"] == "SUCCEEDED"

    listed = await client.get("/api/v1/model-configs", headers=headers)
    assert listed.json()["data"]["total"] == 0

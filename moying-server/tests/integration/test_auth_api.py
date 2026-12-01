"""Auth API 集成测试。"""

from __future__ import annotations

import pytest

from tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_register_login_refresh_logout(client, origin_headers) -> None:
    data = await register_and_login(client)
    assert data["user"]["phone"] == "13800000000"
    assert "email" not in data["user"]
    assert data["session_expires_in"] == 86400
    assert client.cookies.get("moying_refresh_token")

    me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["data"]["phone"] == "13800000000"

    refreshed = await client.post("/api/v1/auth/refresh", headers=origin_headers)
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["data"]["access_token"]

    logout = await client.post("/api/v1/auth/logout", headers=origin_headers)
    assert logout.status_code == 200
    missing = await client.post("/api/v1/auth/refresh", headers=origin_headers)
    assert missing.status_code == 401


@pytest.mark.asyncio
async def test_refresh_reuse_revokes_family(client, origin_headers) -> None:
    await register_and_login(client)
    old_token = client.cookies.get("moying_refresh_token")
    first_refresh = await client.post("/api/v1/auth/refresh", headers=origin_headers)
    assert first_refresh.status_code == 200
    new_token = client.cookies.get("moying_refresh_token")
    assert new_token != old_token

    client.cookies.clear()
    client.cookies.set("moying_refresh_token", old_token)
    replay = await client.post("/api/v1/auth/refresh", headers=origin_headers)
    assert replay.status_code == 401

    client.cookies.clear()
    client.cookies.set("moying_refresh_token", new_token)
    revoked = await client.post("/api/v1/auth/refresh", headers=origin_headers)
    assert revoked.status_code == 401


@pytest.mark.asyncio
async def test_refresh_requires_allowed_origin(client) -> None:
    await register_and_login(client)
    response = await client.post("/api/v1/auth/refresh")
    assert response.status_code == 403
    assert response.json()["data"]["error_code"] == "ORIGIN_NOT_ALLOWED"


@pytest.mark.asyncio
async def test_refresh_accepts_loopback_ip_origin(client) -> None:
    await register_and_login(client)
    response = await client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "http://127.0.0.1:5173"},
    )
    assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_sse_requires_bearer_authentication(client) -> None:
    response = await client.get("/api/v1/events/stream")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_register_rejects_invalid_or_duplicate_phone(client) -> None:
    invalid = await client.post(
        "/api/v1/auth/register",
        json={"phone": "12345", "password": "StrongPassword123"},
    )
    assert invalid.status_code == 422

    first = await client.post(
        "/api/v1/auth/register",
        json={"phone": "13912345678", "password": "StrongPassword123"},
    )
    assert first.status_code == 200, first.text
    assert first.json()["data"]["phone"] == "13912345678"

    duplicate = await client.post(
        "/api/v1/auth/register",
        json={"phone": "13912345678", "password": "AnotherPassword123"},
    )
    assert duplicate.status_code == 409


@pytest.mark.asyncio
async def test_register_requires_phone(client) -> None:
    response = await client.post(
        "/api/v1/auth/register",
        json={"password": "StrongPassword123"},
    )
    assert response.status_code == 422
    errors = response.json()["data"]["details"]["errors"]
    assert any(error["loc"][-1] == "phone" for error in errors)

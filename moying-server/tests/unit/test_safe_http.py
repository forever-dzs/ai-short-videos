"""SSRF validation, DNS pinning inputs, and Provider registry capabilities."""

from __future__ import annotations

import asyncio
import socket
import time

import httpcore
import pytest

from app.core.config import get_settings
from app.core.constants import ModelType
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.core.safe_http import (
    ProviderProtocolError,
    SafeHttpClient,
    UnsafeUrlError,
    resolve_safe_url,
    validate_base_url,
)
from app.providers.registry import build_provider_registry


def _settings(**updates):
    return get_settings().model_copy(update=updates)


@pytest.mark.asyncio
async def test_safe_url_pins_public_dns_result() -> None:
    settings = _settings(provider_allowed_ports="443")

    def resolver(_host: str, _port: int):
        return [("93.184.216.34", socket.AF_INET)]

    target = await resolve_safe_url(
        "https://api.example.com/v1",
        settings,
        resolver=resolver,
    )
    assert target.host == "api.example.com"
    assert target.pinned_ip == "93.184.216.34"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "http://api.example.com/v1",
        "https://localhost/v1",
        "https://127.0.0.1/v1",
        "https://10.0.0.2/v1",
        "https://169.254.169.254/latest/meta-data",
        "https://user:password@api.example.com/v1",
        "https://api.example.com:8443/v1",
        "https://api.example.com/v1?target=metadata",
    ],
)
async def test_safe_base_url_rejects_unsafe_inputs(url: str) -> None:
    def resolver(_host: str, _port: int):
        return [("93.184.216.34", socket.AF_INET)]

    with pytest.raises(UnsafeUrlError):
        await validate_base_url(url, _settings(), resolver=resolver)


@pytest.mark.asyncio
async def test_mixed_public_and_private_dns_is_rejected() -> None:
    def resolver(_host: str, _port: int):
        return [
            ("93.184.216.34", socket.AF_INET),
            ("127.0.0.1", socket.AF_INET),
        ]

    with pytest.raises(UnsafeUrlError):
        await resolve_safe_url(
            "https://api.example.com/v1",
            _settings(),
            resolver=resolver,
        )


@pytest.mark.asyncio
async def test_private_host_requires_explicit_environment_allowlist() -> None:
    def resolver(_host: str, _port: int):
        return [("127.0.0.1", socket.AF_INET)]

    settings = _settings(
        provider_allow_http=True,
        provider_allowed_hosts="localhost",
        provider_allowed_ports="8080",
    )
    target = await resolve_safe_url(
        "http://localhost:8080/v1",
        settings,
        resolver=resolver,
    )
    assert target.pinned_ip == "127.0.0.1"


@pytest.mark.asyncio
async def test_safe_url_resolution_does_not_block_event_loop() -> None:
    flow: list[str] = []

    def resolver(_host: str, _port: int):
        flow.append("resolver_started")
        time.sleep(0.1)
        flow.append("resolver_finished")
        return [("93.184.216.34", socket.AF_INET)]

    async def heartbeat() -> None:
        await asyncio.sleep(0.01)
        flow.append("heartbeat")

    await asyncio.gather(
        resolve_safe_url(
            "https://api.example.com/v1",
            _settings(),
            resolver=resolver,
        ),
        heartbeat(),
    )

    assert flow.index("heartbeat") < flow.index("resolver_finished")


@pytest.mark.asyncio
async def test_safe_http_request_has_total_timeout(monkeypatch) -> None:
    client = SafeHttpClient(_settings(provider_request_timeout_seconds=1))

    async def slow_request(*_args, **_kwargs):
        await asyncio.sleep(2)

    monkeypatch.setattr(client, "_request", slow_request)

    with pytest.raises(TimeoutError):
        await client.request("GET", "https://api.example.com/v1")


@pytest.mark.asyncio
async def test_protocol_errors_are_wrapped_as_provider_transport_errors(
    monkeypatch,
) -> None:
    class ProtocolErrorPool:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def stream(self, *_args, **_kwargs):
            class StreamContext:
                async def __aenter__(self):
                    raise httpcore.RemoteProtocolError("incomplete response")

                async def __aexit__(self, *_args):
                    return None

            return StreamContext()

        async def aclose(self) -> None:
            return None

    monkeypatch.setattr("app.core.safe_http.httpcore.AsyncConnectionPool", ProtocolErrorPool)

    def resolver(_host: str, _port: int):
        return [("93.184.216.34", socket.AF_INET)]

    client = SafeHttpClient(_settings(), resolver=resolver)
    with pytest.raises(ProviderProtocolError, match="Provider"):
        await client.request("GET", "https://api.example.com/v1")


def test_provider_registry_capabilities_are_explicit() -> None:
    registry = build_provider_registry(_settings(app_env="test"))
    custom = registry.get_for_model_type("custom-http", "LLM")
    assert custom.supports_model_type(ModelType.LLM)
    assert custom.supports_model_type(ModelType.IMAGE)
    assert custom.supports_model_type(ModelType.VIDEO)

    with pytest.raises(AppError) as unsupported:
        registry.get_for_model_type("removed-adapter", "IMAGE")
    assert unsupported.value.error_code == ErrorCode.UNSUPPORTED_PROVIDER

    production = build_provider_registry(_settings(app_env="production"))
    assert "mock" not in production.registered_names
    assert production.registered_names == ("custom-http",)

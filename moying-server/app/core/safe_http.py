"""SSRF-safe HTTP client for user-configured Provider endpoints."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
import ssl
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpcore

from app.core.config import Settings

Resolver = Callable[[str, int], Iterable[tuple[str, int] | str]]


class UnsafeUrlError(ValueError):
    """The URL cannot be used for a server-side Provider request."""


class ProviderResponseTooLarge(ValueError):
    """The Provider response exceeded the configured safety boundary."""


class ProviderProtocolError(OSError):
    """Provider returned an invalid or incomplete HTTP protocol response."""


@dataclass(frozen=True)
class SafeUrlTarget:
    url: str
    host: str
    port: int
    pinned_ip: str
    scheme: str


@dataclass(frozen=True)
class SafeHttpResponse:
    status_code: int
    headers: dict[str, str]
    content: bytes
    latency_ms: int


class _PinnedNetworkBackend(httpcore.AsyncNetworkBackend):
    """Resolve once, then force the socket connection to the validated address."""

    def __init__(self, pins: dict[str, str]) -> None:
        self._pins = {key.lower().rstrip("."): value for key, value in pins.items()}
        self._backend = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # noqa: ASYNC109
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        pinned = self._pins.get(host.lower().rstrip("."), host)
        return await self._backend.connect_tcp(
            pinned,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,  # noqa: ASYNC109
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        return await self._backend.connect_unix_socket(
            path,
            timeout=timeout,
            socket_options=socket_options,
        )

    async def sleep(self, seconds: float) -> None:
        await self._backend.sleep(seconds)


def _default_resolver(host: str, port: int) -> list[tuple[str, int]]:
    records = socket.getaddrinfo(
        host,
        port,
        type=socket.SOCK_STREAM,
        proto=socket.IPPROTO_TCP,
    )
    addresses: list[tuple[str, int]] = []
    seen: set[str] = set()
    for family, _socktype, _proto, _canonname, sockaddr in records:
        address = sockaddr[0]
        if address in seen:
            continue
        seen.add(address)
        addresses.append((address, family))
    return addresses


def _normalize_host(host: str) -> str:
    normalized = host.strip().lower().rstrip(".")
    if not normalized:
        raise UnsafeUrlError("URL 缺少主机名")
    try:
        return normalized.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise UnsafeUrlError("URL 主机名无效") from exc


def _parse_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    try:
        return ipaddress.ip_address(value)
    except ValueError as exc:
        raise UnsafeUrlError("DNS 返回了无效地址") from exc


async def resolve_safe_url(
    url: str,
    settings: Settings,
    *,
    resolver: Resolver | None = None,
    require_base_url: bool = False,
) -> SafeUrlTarget:
    """Validate a public URL and pin one globally routable DNS result."""
    candidate = url.strip()
    parsed = urlsplit(candidate)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise UnsafeUrlError("仅支持 HTTP/HTTPS URL")
    if scheme == "http" and not settings.provider_allow_http:
        raise UnsafeUrlError("当前环境不允许 HTTP Provider URL")
    if parsed.username or parsed.password:
        raise UnsafeUrlError("URL 不得包含用户信息")
    if parsed.fragment:
        raise UnsafeUrlError("URL 不得包含片段")
    if require_base_url and parsed.query:
        raise UnsafeUrlError("Base URL 不得包含查询参数")
    host = _normalize_host(parsed.hostname or "")
    try:
        port = parsed.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise UnsafeUrlError("URL 端口无效") from exc
    if port not in settings.provider_allowed_port_set:
        raise UnsafeUrlError("URL 端口不在允许范围内")

    allowed_hosts = settings.provider_allowed_host_set
    exact_allowlisted = host in allowed_hosts
    if not exact_allowlisted and (host == "localhost" or host.endswith(".localhost")):
        raise UnsafeUrlError("URL 指向本机地址")
    lookup_host = host
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None

    if literal is not None:
        family = socket.AF_INET6 if literal.version == 6 else socket.AF_INET
        records: list[tuple[str, int]] = [(str(literal), family)]
    else:
        lookup = resolver or _default_resolver
        resolved_records = await asyncio.to_thread(lookup, lookup_host, port)
        records = [
            (address, family)
            for address, family in (
                (item[0], item[1]) if isinstance(item, tuple) else (item, socket.AF_UNSPEC)
                for item in resolved_records
            )
        ]
    if not records:
        raise UnsafeUrlError("URL 主机无法解析")

    validated: list[str] = []
    for address, _family in records:
        parsed_ip = _parse_ip(address)
        if not exact_allowlisted and not parsed_ip.is_global:
            raise UnsafeUrlError("URL 指向非公网地址")
        validated.append(str(parsed_ip))
    pinned_ip = sorted(validated, key=lambda item: ":" in item)[0]
    return SafeUrlTarget(
        url=candidate,
        host=host,
        port=port,
        pinned_ip=pinned_ip,
        scheme=scheme,
    )


async def validate_base_url(
    base_url: str,
    settings: Settings,
    *,
    resolver: Resolver | None = None,
) -> str:
    target = await resolve_safe_url(
        base_url,
        settings,
        resolver=resolver,
        require_base_url=True,
    )
    return target.url.rstrip("/")


class SafeHttpClient:
    """HTTP client that cannot connect to unvalidated DNS results."""

    def __init__(
        self,
        settings: Settings,
        *,
        resolver: Resolver | None = None,
    ) -> None:
        self.settings = settings
        self.resolver = resolver

    async def __aenter__(self) -> SafeHttpClient:
        return self

    async def __aexit__(self, *_args) -> None:
        return None

    async def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        max_bytes: int | None = None,
    ) -> SafeHttpResponse:
        return await self.request("GET", url, headers=headers, max_bytes=max_bytes)

    async def post(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
        max_bytes: int | None = None,
    ) -> SafeHttpResponse:
        return await self.request(
            "POST",
            url,
            headers=headers,
            content=content,
            max_bytes=max_bytes,
        )

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
        max_bytes: int | None = None,
    ) -> SafeHttpResponse:
        async with asyncio.timeout(self.settings.provider_request_timeout_seconds):
            return await self._request(
                method,
                url,
                headers=headers,
                content=content,
                max_bytes=max_bytes,
            )

    async def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
        max_bytes: int | None = None,
    ) -> SafeHttpResponse:
        target = await resolve_safe_url(
            url,
            self.settings,
            resolver=self.resolver,
        )
        limit = max_bytes or self.settings.provider_max_response_bytes
        pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl.create_default_context(),
            max_connections=1,
            max_keepalive_connections=0,
            retries=0,
            network_backend=_PinnedNetworkBackend({target.host: target.pinned_ip}),
        )
        started = time.perf_counter()
        try:
            try:
                async with pool.stream(
                    method,
                    target.url,
                    headers=headers,
                    content=content,
                    extensions={
                        "timeout": {
                            "connect": self.settings.provider_connect_timeout_seconds,
                            "read": self.settings.provider_read_timeout_seconds,
                            "write": self.settings.provider_read_timeout_seconds,
                            "pool": self.settings.provider_connect_timeout_seconds,
                        }
                    },
                ) as response:
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_stream():
                        total += len(chunk)
                        if total > limit:
                            raise ProviderResponseTooLarge("Provider 响应体超过安全上限")
                        chunks.append(chunk)
                    return SafeHttpResponse(
                        status_code=int(response.status),
                        headers={
                            key.decode("ascii", errors="ignore"): value.decode(
                                "ascii",
                                errors="ignore",
                            )
                            for key, value in response.headers
                        },
                        content=b"".join(chunks),
                        latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    )
            except httpcore.TimeoutException as exc:
                raise TimeoutError("Provider 请求超时") from exc
            except httpcore.ProtocolError as exc:
                raise ProviderProtocolError("Provider 响应协议错误") from exc
            except httpcore.NetworkError as exc:
                raise OSError("Provider 网络连接失败") from exc
        finally:
            await pool.aclose()

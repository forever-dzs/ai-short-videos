"""真实 HTTP SSE 并发压测；以文档初始容量 100 连接为默认目标。"""

from __future__ import annotations

import asyncio
import os
import uuid

import httpx


async def main() -> None:
    base_url = os.getenv("API_BASE_URL", "http://127.0.0.1:8000/api/v1").rstrip("/")
    connections = int(os.getenv("SSE_CONNECTIONS", "100"))
    hold_seconds = float(os.getenv("SSE_HOLD_SECONDS", "3"))
    phone = f"139{int(uuid.uuid4().int % 100_000_000):08d}"
    password = "StrongPassword123"
    timeout = httpx.Timeout(hold_seconds + 20, connect=10)
    limits = httpx.Limits(max_connections=connections + 10, max_keepalive_connections=0)
    async with httpx.AsyncClient(
        base_url=base_url,
        timeout=timeout,
        limits=limits,
    ) as client:
        register = await client.post(
            "/auth/register",
            json={"phone": phone, "password": password},
        )
        if register.status_code not in {200, 409}:
            raise RuntimeError(f"register failed: {register.status_code} {register.text}")
        login = await client.post(
            "/auth/login",
            json={"phone": phone, "password": password},
        )
        login.raise_for_status()
        token = login.json()["data"]["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
    ready = 0
    release = asyncio.Event()
    all_ready = asyncio.Event()
    lock = asyncio.Lock()

    async def connect_once(client: httpx.AsyncClient, index: int) -> None:
        nonlocal ready
        async with client.stream(
            "GET",
            "/events/stream",
            headers={**headers, "Last-Event-ID": "0"},
        ) as response:
            if response.status_code != 200:
                body = await response.aread()
                raise RuntimeError(f"SSE {index} failed: {response.status_code} {body!r}")
            async for line in response.aiter_lines():
                if line.startswith(": connected"):
                    async with lock:
                        ready += 1
                        if ready == connections:
                            all_ready.set()
                    await release.wait()
                    return
            raise RuntimeError(f"SSE {index} closed before connected")

    async with httpx.AsyncClient(
        base_url=base_url,
        timeout=timeout,
        limits=limits,
    ) as stream_client:
        tasks = [
            asyncio.create_task(connect_once(stream_client, index)) for index in range(connections)
        ]
        try:
            await asyncio.wait_for(all_ready.wait(), timeout=20)
            await asyncio.sleep(hold_seconds)
            print(f"sse_load=ok connections={connections} hold_seconds={hold_seconds}")
        except Exception:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
        finally:
            release.set()
            await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())

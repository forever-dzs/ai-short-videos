"""SSE polling must not keep database transactions open while idle."""

from __future__ import annotations

import uuid

import pytest

from app.core.config import get_settings
from app.realtime.sse_router import _event_stream


class FakeRequest:
    async def is_disconnected(self) -> bool:
        return False


class FakeSession:
    def __init__(self) -> None:
        self.rollback_calls = 0

    async def rollback(self) -> None:
        self.rollback_calls += 1


class FakeEventService:
    def __init__(self, *_args, **_kwargs) -> None:
        pass

    async def ensure_cursor_valid(self, _after_id: int) -> None:
        return None

    async def fetch_after(self, **_kwargs):
        return []

    @staticmethod
    def format_sse(_event) -> str:
        return ""


class FakePubSub:
    async def get_message(self, **_kwargs):
        return None

    async def unsubscribe(self, _channel: str) -> None:
        return None

    async def aclose(self) -> None:
        return None


class FakeEventBus:
    channel = "events"

    async def pubsub(self):
        return FakePubSub()


@pytest.mark.asyncio
async def test_event_stream_rolls_back_after_each_database_read(monkeypatch) -> None:
    monkeypatch.setattr("app.realtime.sse_router.EventService", FakeEventService)

    async def timeout_wait(_awaitable, **_kwargs):
        close = getattr(_awaitable, "close", None)
        if close is not None:
            close()
        raise TimeoutError

    monkeypatch.setattr("app.realtime.sse_router.asyncio.wait_for", timeout_wait)
    session = FakeSession()
    settings = get_settings().model_copy(
        update={
            "sse_max_connection_seconds": 1,
            "sse_heartbeat_seconds": 1,
        }
    )
    chunks = [
        chunk
        async for chunk in _event_stream(
            request=FakeRequest(),
            user_id=uuid.uuid4(),
            after_id=0,
            session=session,
            settings=settings,
            event_bus=FakeEventBus(),
        )
    ]
    assert chunks == [": connected\n\n", ": heartbeat\n\n"]
    assert session.rollback_calls >= 2

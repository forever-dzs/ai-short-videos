"""全局 SSE 连接路由。"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_event_bus, settings_dependency
from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models.user import User
from app.db.session import get_db
from app.realtime.event_bus import RedisEventBus
from app.realtime.event_service import EventService

router = APIRouter(prefix="/events", tags=["SSE"])
logger = get_logger(__name__)


async def _event_stream(
    *,
    request: Request,
    user_id,
    after_id: int,
    session: AsyncSession,
    settings: Settings,
    event_bus: RedisEventBus,
) -> AsyncIterator[str]:
    service = EventService(session, settings, event_bus)
    pubsub = await event_bus.pubsub()
    cursor = after_id
    elapsed = 0
    idle_seconds = 0
    try:
        await service.ensure_cursor_valid(cursor)
        await session.rollback()
        yield ": connected\n\n"
        while elapsed < settings.sse_max_connection_seconds:
            if await request.is_disconnected():
                break
            events = await service.fetch_after(user_id=user_id, after_id=cursor)
            formatted_events = [
                (event.id, service.format_sse(event))
                for event in events
            ]
            await session.rollback()
            if formatted_events:
                for event_id, chunk in formatted_events:
                    cursor = event_id
                    idle_seconds = 0
                    yield chunk
                continue
            timeout = min(
                settings.sse_heartbeat_seconds,
                settings.sse_max_connection_seconds - elapsed,
            )
            message = None
            with contextlib.suppress(asyncio.TimeoutError):
                message = await asyncio.wait_for(
                    pubsub.get_message(ignore_subscribe_messages=True, timeout=timeout),
                    timeout=timeout,
                )
            if message is None:
                idle_seconds += timeout
                if idle_seconds >= settings.sse_heartbeat_seconds:
                    yield ": heartbeat\n\n"
                    idle_seconds = 0
            elapsed += timeout
    except asyncio.CancelledError:
        raise
    except Exception:
        with contextlib.suppress(Exception):
            await session.rollback()
        logger.exception("sse_stream_failed", user_id=str(user_id), after_id=cursor)
    finally:
        await pubsub.unsubscribe(event_bus.channel)
        await pubsub.aclose()


@router.get("/stream")
async def stream_events(
    request: Request,
    last_event_id: int | None = Header(default=None, alias="Last-Event-ID"),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> StreamingResponse:
    stream = _event_stream(
        request=request,
        user_id=current_user.id,
        after_id=max(last_event_id or 0, 0),
        session=session,
        settings=settings,
        event_bus=event_bus,
    )
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )

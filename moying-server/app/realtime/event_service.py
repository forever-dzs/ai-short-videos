"""PostgreSQL 权威事件持久化、游标与补偿。"""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.db.models.event import EventCursor, SSEEvent
from app.realtime.event_bus import RedisEventBus
from app.realtime.event_schemas import EventCompensationPage, SSEEventRecord
from app.utils.datetime import utc_now


class EventService:
    """事件写入必须先锁全局游标行，提交后才允许通过 Redis 唤醒。"""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        event_bus: RedisEventBus | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.event_bus = event_bus

    async def stage_event(
        self,
        *,
        user_id: uuid.UUID,
        event_type: str,
        payload: dict,
        project_id: uuid.UUID | None = None,
        job_id: uuid.UUID | None = None,
    ) -> SSEEvent:
        """
        在调用方事务中写入事件并推进游标。

        行锁持有到调用方 commit/rollback，保证先提交的事务一定先拥有较小 ID。
        """
        cursor = await self.session.scalar(
            select(EventCursor).where(EventCursor.stream_name == "global").with_for_update()
        )
        if cursor is None:
            cursor = EventCursor(stream_name="global", last_id=0)
            self.session.add(cursor)
            await self.session.flush()
        event = SSEEvent(
            user_id=user_id,
            project_id=project_id,
            job_id=job_id,
            event_type=event_type,
            payload=payload,
            expires_at=utc_now() + timedelta(days=self.settings.sse_event_retention_days),
        )
        self.session.add(event)
        await self.session.flush()
        cursor.last_id = event.id
        await self.session.flush()
        return event

    async def publish(
        self,
        *,
        user_id: uuid.UUID,
        event_type: str,
        payload: dict,
        project_id: uuid.UUID | None = None,
        job_id: uuid.UUID | None = None,
    ) -> SSEEvent:
        """独立事件的事务边界；Job 状态事件应使用 stage_event 与状态同事务。"""
        event = await self.stage_event(
            user_id=user_id,
            event_type=event_type,
            payload=payload,
            project_id=project_id,
            job_id=job_id,
        )
        await self.session.commit()
        await self.notify_after_commit(event)
        return event

    async def notify_after_commit(self, event: SSEEvent) -> None:
        if self.event_bus is not None:
            await self.event_bus.notify(str(event.user_id), event.id)

    async def ensure_cursor_valid(self, after_id: int) -> None:
        """
        事件已被清理且游标落在清理边界之前时，要求客户端重新拉取快照。

        当前 schema 没有用户级保留边界表，因此采用全局最小保留 ID 的保守判定。
        """
        if after_id <= 0:
            return
        oldest = await self.session.scalar(
            select(func.min(SSEEvent.id)).where(SSEEvent.expires_at > utc_now())
        )
        if oldest is not None and after_id < int(oldest) - 1:
            raise AppError(
                409,
                ErrorCode.EVENT_CURSOR_EXPIRED,
                "事件游标已过期，请重新拉取业务快照",
            )

    async def compensation(
        self,
        *,
        user_id: uuid.UUID,
        after_id: int,
        job_id: uuid.UUID | None = None,
        limit: int | None = None,
    ) -> EventCompensationPage:
        await self.ensure_cursor_valid(after_id)
        page_size = limit or self.settings.sse_compensation_page_size
        filters = [
            SSEEvent.user_id == user_id,
            SSEEvent.id > after_id,
            SSEEvent.expires_at > utc_now(),
            SSEEvent.event_type != "permission.changed",
        ]
        if job_id is not None:
            filters.append(SSEEvent.job_id == job_id)
        rows = list(
            (
                await self.session.scalars(
                    select(SSEEvent)
                    .where(*filters)
                    .order_by(SSEEvent.id.asc())
                    .limit(page_size + 1)
                )
            ).all()
        )
        has_more = len(rows) > page_size
        visible = rows[:page_size]
        next_after_id = visible[-1].id if visible else after_id
        return EventCompensationPage(
            items=[self.to_record(row) for row in visible],
            next_after_id=next_after_id,
            has_more=has_more,
        )

    async def fetch_after(
        self,
        *,
        user_id: uuid.UUID,
        after_id: int,
        limit: int = 100,
    ) -> list[SSEEvent]:
        return list(
            (
                await self.session.scalars(
                    select(SSEEvent)
                    .where(
                        SSEEvent.user_id == user_id,
                        SSEEvent.id > after_id,
                        SSEEvent.expires_at > utc_now(),
                    )
                    .order_by(SSEEvent.id.asc())
                    .limit(limit)
                )
            ).all()
        )

    @staticmethod
    def to_record(event: SSEEvent) -> SSEEventRecord:
        return SSEEventRecord(
            event_id=event.id,
            event=event.event_type,
            data=event.payload,
            created_at=event.created_at,
        )

    @staticmethod
    def format_sse(event: SSEEvent) -> str:
        import json

        data = json.dumps(event.payload, ensure_ascii=False, separators=(",", ":"))
        return f"id: {event.id}\nevent: {event.event_type}\ndata: {data}\n\n"

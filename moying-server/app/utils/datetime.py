"""UTC 时间工具。"""

from datetime import UTC, datetime


def utc_now() -> datetime:
    return datetime.now(UTC)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def utc_day_start(value: datetime | None = None) -> datetime:
    current = ensure_utc(value or utc_now())
    return current.replace(hour=0, minute=0, second=0, microsecond=0)

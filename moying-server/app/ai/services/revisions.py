"""Resolve the immutable revision limit captured in a job snapshot."""

from __future__ import annotations

from app.db.models.job import Job

ANALYSIS_DEPTH_CHUNKS = {
    "FAST": 2,
    "STANDARD": 5,
    "DEEP": 8,
}


def resolve_revision_limit(job: Job, *, default: int) -> int:
    payload = getattr(job, "input_payload", None)
    raw = payload.get("review_revision_limit", default) if isinstance(payload, dict) else default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return min(max(value, 0), 5)


def resolve_analysis_max_chunks(job: Job, *, default: int) -> int:
    payload = getattr(job, "input_payload", None)
    if isinstance(payload, dict):
        raw = payload.get("analysis_max_chunks")
        try:
            value = int(raw)
        except (TypeError, ValueError):
            value = None
        if value is not None:
            return min(max(value, 1), 8)
        depth = str(payload.get("analysis_depth") or "").upper()
        if depth in ANALYSIS_DEPTH_CHUNKS:
            return ANALYSIS_DEPTH_CHUNKS[depth]
    return min(max(default, 1), 8)


def resolve_transient_retry(
    job: Job,
    *,
    default_limit: int,
    default_backoff_seconds: int,
) -> tuple[int, int]:
    payload = getattr(job, "input_payload", None)
    if not isinstance(payload, dict):
        return default_limit, default_backoff_seconds
    try:
        retry_limit = int(payload.get("transient_retry_limit", default_limit))
    except (TypeError, ValueError):
        retry_limit = default_limit
    try:
        backoff = int(payload.get("retry_backoff_seconds", default_backoff_seconds))
    except (TypeError, ValueError):
        backoff = default_backoff_seconds
    return min(max(retry_limit, 0), 3), min(max(backoff, 5), 120)

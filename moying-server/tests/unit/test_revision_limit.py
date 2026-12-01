"""Revision limits captured in Job payloads."""

from __future__ import annotations

from app.ai.services.revisions import (
    resolve_analysis_max_chunks,
    resolve_revision_limit,
    resolve_transient_retry,
)
from app.db.models.job import Job


def _job(payload: dict) -> Job:
    return Job(input_payload=payload)


def test_revision_limit_uses_job_snapshot_and_clamps() -> None:
    assert resolve_revision_limit(_job({"review_revision_limit": 3}), default=2) == 3
    assert resolve_revision_limit(_job({"review_revision_limit": 99}), default=2) == 5
    assert resolve_revision_limit(_job({"review_revision_limit": -2}), default=2) == 0
    assert resolve_revision_limit(_job({}), default=2) == 2
    assert resolve_revision_limit(_job({"review_revision_limit": "bad"}), default=2) == 2


def test_analysis_depth_and_retry_policy_use_job_snapshot() -> None:
    assert (
        resolve_analysis_max_chunks(
            _job({"analysis_depth": "DEEP"}),
            default=5,
        )
        == 8
    )
    assert (
        resolve_transient_retry(
            _job(
                {
                    "transient_retry_limit": 3,
                    "retry_backoff_seconds": 45,
                }
            ),
            default_limit=1,
            default_backoff_seconds=15,
        )
        == (3, 45)
    )

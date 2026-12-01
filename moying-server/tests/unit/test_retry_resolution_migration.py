"""Retry resolution backfill migration."""

from __future__ import annotations

import importlib
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa

migration = importlib.import_module("app.db.migrations.versions.0013_retry_resolution")


def _date(seconds: int) -> datetime:
    return datetime(2026, 11, 28, tzinfo=UTC) + timedelta(seconds=seconds)


def test_retry_resolution_backfill_marks_all_failed_ancestors() -> None:
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    jobs = sa.Table(
        "jobs",
        metadata,
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("parent_job_id", sa.String),
        sa.Column("status", sa.String),
        sa.Column("created_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("retry_resolved_by_job_id", sa.String),
        sa.Column("retry_resolved_at", sa.DateTime(timezone=True)),
    )
    metadata.create_all(engine)

    with engine.begin() as connection:
        connection.execute(
            jobs.insert(),
            [
                {
                    "id": "root",
                    "parent_job_id": None,
                    "status": "FAILED",
                    "created_at": _date(0),
                    "finished_at": _date(1),
                },
                {
                    "id": "middle",
                    "parent_job_id": "root",
                    "status": "FAILED",
                    "created_at": _date(2),
                    "finished_at": _date(3),
                },
                {
                    "id": "resolved",
                    "parent_job_id": "middle",
                    "status": "SUCCEEDED",
                    "created_at": _date(4),
                    "finished_at": _date(5),
                },
            ],
        )
        migration._backfill_resolutions(connection)
        rows = connection.execute(
            sa.select(
                jobs.c.id,
                jobs.c.status,
                jobs.c.retry_resolved_by_job_id,
            ).order_by(jobs.c.id)
        ).mappings()
        values = {row["id"]: row for row in rows}

    assert values["root"]["status"] == "FAILED"
    assert values["middle"]["status"] == "FAILED"
    assert values["root"]["retry_resolved_by_job_id"] == "resolved"
    assert values["middle"]["retry_resolved_by_job_id"] == "resolved"
    assert values["resolved"]["retry_resolved_by_job_id"] is None

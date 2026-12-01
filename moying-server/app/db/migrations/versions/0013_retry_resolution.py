"""Track failed retry ancestors resolved by a successful descendant."""

from __future__ import annotations

from collections import defaultdict

import sqlalchemy as sa
from alembic import op

revision = "0013_retry_resolution"
down_revision = "0012_retry_chain_integrity"
branch_labels = None
depends_on = None


def _ensure_columns(bind) -> None:
    columns = {column["name"] for column in sa.inspect(bind).get_columns("jobs")}
    if "retry_resolved_by_job_id" not in columns:
        op.add_column(
            "jobs",
            sa.Column("retry_resolved_by_job_id", sa.Uuid(), nullable=True),
        )
    if "retry_resolved_at" not in columns:
        op.add_column(
            "jobs",
            sa.Column("retry_resolved_at", sa.DateTime(timezone=True), nullable=True),
        )


def _backfill_resolutions(bind) -> None:
    rows = (
        bind.execute(
            sa.text(
                """
                SELECT id, parent_job_id, status, created_at, finished_at,
                       retry_resolved_by_job_id
                FROM jobs
                """
            )
        )
        .mappings()
        .all()
    )
    jobs = {str(row["id"]): row for row in rows}
    children: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        if row["parent_job_id"] is not None:
            children[str(row["parent_job_id"])].append(str(row["id"]))

    def successful_descendants(job_id: str, visited: set[str]) -> list:
        found = []
        for child_id in children.get(job_id, []):
            if child_id in visited:
                continue
            visited.add(child_id)
            child = jobs.get(child_id)
            if child is None:
                continue
            if child["status"] == "SUCCEEDED":
                found.append(child)
            found.extend(successful_descendants(child_id, visited))
        return found

    for job in rows:
        if job["status"] != "FAILED" or job["retry_resolved_by_job_id"] is not None:
            continue
        resolved_by = successful_descendants(str(job["id"]), {str(job["id"])})
        if not resolved_by:
            continue
        latest = max(resolved_by, key=lambda item: (item["created_at"], str(item["id"])))
        bind.execute(
            sa.text(
                """
                UPDATE jobs
                SET retry_resolved_by_job_id = :resolved_by,
                    retry_resolved_at = :resolved_at
                WHERE id = :job_id
                """
            ),
            {
                "resolved_by": latest["id"],
                "resolved_at": latest["finished_at"] or latest["created_at"],
                "job_id": job["id"],
            },
        )


def upgrade() -> None:
    bind = op.get_bind()
    _ensure_columns(bind)
    _backfill_resolutions(bind)
    index_names = {index["name"] for index in sa.inspect(bind).get_indexes("jobs")}
    if "idx_jobs_retry_resolved_by" not in index_names:
        op.create_index(
            "idx_jobs_retry_resolved_by",
            "jobs",
            ["retry_resolved_by_job_id"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    index_names = {index["name"] for index in sa.inspect(bind).get_indexes("jobs")}
    if "idx_jobs_retry_resolved_by" in index_names:
        op.drop_index("idx_jobs_retry_resolved_by", table_name="jobs")
    columns = {column["name"] for column in sa.inspect(bind).get_columns("jobs")}
    if "retry_resolved_at" in columns:
        op.drop_column("jobs", "retry_resolved_at")
    if "retry_resolved_by_job_id" in columns:
        op.drop_column("jobs", "retry_resolved_by_job_id")

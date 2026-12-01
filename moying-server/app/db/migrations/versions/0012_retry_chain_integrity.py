"""Enforce a single direct retry child per job."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012_retry_chain_integrity"
down_revision = "0011_llm_protocol_defaults"
branch_labels = None
depends_on = None


def _detach_duplicate_retry_children(connection) -> None:
    rows = connection.execute(
        sa.text(
            """
            SELECT id, parent_job_id
            FROM jobs
            WHERE parent_job_id IS NOT NULL
            ORDER BY parent_job_id, created_at DESC, id DESC
            """
        )
    ).mappings()
    seen_parents: set[str] = set()
    duplicate_ids: list[object] = []
    for row in rows:
        parent_id = str(row["parent_job_id"])
        if parent_id in seen_parents:
            duplicate_ids.append(row["id"])
        else:
            seen_parents.add(parent_id)
    for job_id in duplicate_ids:
        connection.execute(
            sa.text("UPDATE jobs SET parent_job_id = NULL WHERE id = :job_id"),
            {"job_id": job_id},
        )


def upgrade() -> None:
    _detach_duplicate_retry_children(op.get_bind())
    op.create_index(
        "uq_jobs_parent_job_id",
        "jobs",
        ["parent_job_id"],
        unique=True,
        if_not_exists=True,
        postgresql_where=sa.text("parent_job_id IS NOT NULL"),
        sqlite_where=sa.text("parent_job_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_jobs_parent_job_id", table_name="jobs", if_exists=True)

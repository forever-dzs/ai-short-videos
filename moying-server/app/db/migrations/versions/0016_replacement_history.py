"""Add replacement history metadata to deletion batches."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0016_replacement_history"
down_revision = "0015_asset_relation_source"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("deletion_batches")}
    additions = (
        ("reason", sa.String(64)),
        ("source_job_id", sa.Uuid()),
        ("script_id", sa.Uuid()),
        ("episode_id", sa.Uuid()),
    )
    for name, column_type in additions:
        if name not in columns:
            op.add_column(
                "deletion_batches",
                sa.Column(name, column_type, nullable=True),
            )
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("deletion_batches")}
    if "idx_deletion_batches_replacement_history" not in indexes:
        op.create_index(
            "idx_deletion_batches_replacement_history",
            "deletion_batches",
            ["project_id", "status", "requested_at"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    op.drop_index(
        "idx_deletion_batches_replacement_history",
        table_name="deletion_batches",
    )
    if bind.dialect.name == "sqlite":
        return
    columns = {column["name"] for column in sa.inspect(bind).get_columns("deletion_batches")}
    for name in ("episode_id", "script_id", "source_job_id", "reason"):
        if name in columns:
            op.drop_column("deletion_batches", name)

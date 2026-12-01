"""Persist script generation episode count."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_script_episode_count"
down_revision = "0002_unique_enabled_model_config"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("scripts")}
    if "episode_count" not in columns:
        op.add_column(
            "scripts",
            sa.Column(
                "episode_count",
                sa.Integer(),
                nullable=False,
                server_default="20",
            )
        )
    if bind.dialect.name == "postgresql":
        constraints = {
            constraint["name"]
            for constraint in sa.inspect(bind).get_check_constraints("scripts")
        }
        if "scripts_episode_count" not in constraints:
            op.create_check_constraint(
                "scripts_episode_count",
                "scripts",
                "episode_count BETWEEN 1 AND 60",
            )

    if bind.dialect.name == "postgresql":
        op.execute(
            """
            UPDATE scripts AS script
            SET episode_count = COALESCE(
                (
                    SELECT (job.input_payload->>'episode_count')::integer
                    FROM jobs AS job
                    WHERE job.job_type = 'GENERATE_SCRIPT'
                      AND job.input_payload->>'script_id' = script.id::text
                    ORDER BY job.created_at DESC
                    LIMIT 1
                ),
                20
            )
            """
        )
    else:
        op.execute(
            """
            UPDATE scripts
            SET episode_count = COALESCE(
                (
                    SELECT CAST(json_extract(job.input_payload, '$.episode_count') AS INTEGER)
                    FROM jobs AS job
                    WHERE job.job_type = 'GENERATE_SCRIPT'
                      AND json_extract(job.input_payload, '$.script_id') = scripts.id
                    ORDER BY job.created_at DESC
                    LIMIT 1
                ),
                20
            )
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    columns = {
        column["name"]
        for column in sa.inspect(bind).get_columns("scripts")
    }
    if "episode_count" not in columns:
        return
    constraints = {
        constraint["name"]
        for constraint in sa.inspect(bind).get_check_constraints("scripts")
    }
    if "scripts_episode_count" in constraints:
        op.drop_constraint("scripts_episode_count", "scripts", type_="check")
    op.drop_column("scripts", "episode_count")

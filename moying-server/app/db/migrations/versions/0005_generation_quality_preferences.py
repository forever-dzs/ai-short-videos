"""Add analysis, retry, video, and asset image generation preferences."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_generation_prefs"
down_revision = "0004_user_revision_preferences"
branch_labels = None
depends_on = None

COLUMNS = {
    "analysis_depth": ("VARCHAR(16)", "STANDARD"),
    "transient_retry_limit": ("INTEGER", "1"),
    "retry_backoff_seconds": ("INTEGER", "15"),
    "video_segment_strategy": ("VARCHAR(16)", "AUTO"),
    "asset_image_profile": ("VARCHAR(24)", "STANDARD"),
}

CHECKS = {
    "analysis_depth": "analysis_depth IN ('FAST','STANDARD','DEEP')",
    "transient_retry_limit": "transient_retry_limit BETWEEN 0 AND 3",
    "retry_backoff_seconds": "retry_backoff_seconds BETWEEN 5 AND 120",
    "video_segment_strategy": (
        "video_segment_strategy IN ('AUTO','PREFER_5S','PREFER_10S')"
    ),
    "asset_image_profile": (
        "asset_image_profile IN ('STANDARD','THREE_VIEW','SINGLE_VIEW')"
    ),
}


def upgrade() -> None:
    bind = op.get_bind()
    existing = {
        column["name"]
        for column in sa.inspect(bind).get_columns("user_preferences")
    }
    for column_name, (column_type, default) in COLUMNS.items():
        if column_name in existing:
            continue
        op.add_column(
            "user_preferences",
            sa.Column(
                column_name,
                sa.String(length=24) if "VARCHAR" in column_type else sa.Integer(),
                nullable=False,
                server_default=default,
            ),
        )
    if bind.dialect.name == "postgresql":
        constraints = {
            constraint["name"]
            for constraint in sa.inspect(bind).get_check_constraints("user_preferences")
        }
        for column_name, expression in CHECKS.items():
            constraint_name = f"preferences_{column_name}"
            if constraint_name not in constraints:
                op.create_check_constraint(
                    constraint_name,
                    "user_preferences",
                    expression,
                )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    constraints = {
        constraint["name"]
        for constraint in sa.inspect(bind).get_check_constraints("user_preferences")
    }
    columns = {
        column["name"]
        for column in sa.inspect(bind).get_columns("user_preferences")
    }
    for column_name in COLUMNS:
        constraint_name = f"preferences_{column_name}"
        if constraint_name in constraints:
            op.drop_constraint(
                constraint_name,
                "user_preferences",
                type_="check",
            )
        if column_name in columns:
            op.drop_column("user_preferences", column_name)

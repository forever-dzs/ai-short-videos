"""Add per-node model revision limits to user preferences."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_user_revision_preferences"
down_revision = "0003_script_episode_count"
branch_labels = None
depends_on = None

COLUMNS = {
    "script_revision_limit": "preferences_script_revision_limit",
    "episode_split_revision_limit": "preferences_episode_split_revision_limit",
    "storyboard_revision_limit": "preferences_storyboard_revision_limit",
}


def upgrade() -> None:
    bind = op.get_bind()
    existing = {
        column["name"]
        for column in sa.inspect(bind).get_columns("user_preferences")
    }
    for column_name in COLUMNS:
        if column_name not in existing:
            op.add_column(
                "user_preferences",
                sa.Column(
                    column_name,
                    sa.Integer(),
                    nullable=False,
                    server_default="2",
                ),
            )
    if bind.dialect.name == "postgresql":
        constraints = {
            constraint["name"]
            for constraint in sa.inspect(bind).get_check_constraints("user_preferences")
        }
        for column_name, constraint_name in COLUMNS.items():
            if constraint_name not in constraints:
                op.create_check_constraint(
                    constraint_name,
                    "user_preferences",
                    f"{column_name} BETWEEN 0 AND 5",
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
    for column_name, constraint_name in COLUMNS.items():
        if constraint_name in constraints:
            op.drop_constraint(
                constraint_name,
                "user_preferences",
                type_="check",
            )
        if column_name in columns:
            op.drop_column("user_preferences", column_name)

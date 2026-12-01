"""Store numeric novel analysis chunk limit."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_analysis_chunks"
down_revision = "0005_generation_prefs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {
        column["name"]
        for column in sa.inspect(bind).get_columns("user_preferences")
    }
    if "analysis_max_chunks" not in columns:
        op.add_column(
            "user_preferences",
            sa.Column(
                "analysis_max_chunks",
                sa.Integer(),
                nullable=False,
                server_default="5",
            ),
        )
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            UPDATE user_preferences
            SET analysis_max_chunks = CASE analysis_depth
                WHEN 'FAST' THEN 2
                WHEN 'DEEP' THEN 8
                ELSE 5
            END
            """
        )
        constraints = {
            constraint["name"]
            for constraint in sa.inspect(bind).get_check_constraints("user_preferences")
        }
        if "preferences_analysis_max_chunks" not in constraints:
            op.create_check_constraint(
                "preferences_analysis_max_chunks",
                "user_preferences",
                "analysis_max_chunks BETWEEN 1 AND 8",
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    constraints = {
        constraint["name"]
        for constraint in sa.inspect(bind).get_check_constraints("user_preferences")
    }
    if "preferences_analysis_max_chunks" in constraints:
        op.drop_constraint(
            "preferences_analysis_max_chunks",
            "user_preferences",
            type_="check",
        )
    columns = {
        column["name"]
        for column in sa.inspect(bind).get_columns("user_preferences")
    }
    if "analysis_max_chunks" in columns:
        op.drop_column("user_preferences", "analysis_max_chunks")

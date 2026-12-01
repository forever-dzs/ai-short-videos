"""Track whether a shot asset participates in the video prompt."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008_prompt_reference_selection"
down_revision = "0007_video_prompt_override"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {
        column["name"]
        for column in sa.inspect(bind).get_columns("shot_asset_relations")
    }
    if "prompt_reference_enabled" not in columns:
        op.add_column(
            "shot_asset_relations",
            sa.Column(
                "prompt_reference_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("true"),
            ),
        )


def downgrade() -> None:
    bind = op.get_bind()
    columns = {
        column["name"]
        for column in sa.inspect(bind).get_columns("shot_asset_relations")
    }
    if "prompt_reference_enabled" in columns:
        op.drop_column("shot_asset_relations", "prompt_reference_enabled")

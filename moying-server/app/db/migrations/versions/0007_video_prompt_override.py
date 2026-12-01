"""Store custom shot video prompts separately from generated defaults."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_video_prompt_override"
down_revision = "0006_analysis_chunks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {
        column["name"]
        for column in sa.inspect(bind).get_columns("shot_versions")
    }
    if "video_prompt_override" not in columns:
        op.add_column(
            "shot_versions",
            sa.Column("video_prompt_override", sa.Text(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    columns = {
        column["name"]
        for column in sa.inspect(bind).get_columns("shot_versions")
    }
    if "video_prompt_override" in columns:
        op.drop_column("shot_versions", "video_prompt_override")

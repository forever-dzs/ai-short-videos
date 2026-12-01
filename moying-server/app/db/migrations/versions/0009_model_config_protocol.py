"""Store declarative HTTP protocol settings for custom model providers."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_model_config_protocol"
down_revision = "0008_prompt_reference_selection"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {
        column["name"]
        for column in sa.inspect(bind).get_columns("model_configs")
    }
    if "protocol_config" not in columns:
        op.add_column(
            "model_configs",
            sa.Column("protocol_config", sa.JSON(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    columns = {
        column["name"]
        for column in sa.inspect(bind).get_columns("model_configs")
    }
    if "protocol_config" in columns:
        op.drop_column("model_configs", "protocol_config")

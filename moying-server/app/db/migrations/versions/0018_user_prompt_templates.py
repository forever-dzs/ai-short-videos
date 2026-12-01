"""Add user prompt template overrides."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0018_user_prompt_templates"
down_revision = "0017_replacement_dependencies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    table_names = set(sa.inspect(bind).get_table_names())
    if "user_prompt_templates" not in table_names:
        op.create_table(
            "user_prompt_templates",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("prompt_key", sa.String(length=128), nullable=False),
            sa.Column("base_version", sa.String(length=32), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.CheckConstraint(
                "version > 0",
                name="ck_user_prompt_templates_version",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                name="fk_user_prompt_templates_user_id_users",
                ondelete="RESTRICT",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_user_prompt_templates"),
            sa.UniqueConstraint(
                "user_id",
                "prompt_key",
                name="uq_user_prompt_templates_user_key",
            ),
        )
    indexes = {
        index["name"]
        for index in sa.inspect(bind).get_indexes("user_prompt_templates")
    }
    if "ix_user_prompt_templates_user_id" not in indexes:
        op.create_index(
            "ix_user_prompt_templates_user_id",
            "user_prompt_templates",
            ["user_id"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return
    table_names = set(sa.inspect(bind).get_table_names())
    if "user_prompt_templates" not in table_names:
        return
    indexes = {
        index["name"]
        for index in sa.inspect(bind).get_indexes("user_prompt_templates")
    }
    if "ix_user_prompt_templates_user_id" in indexes:
        op.drop_index(
            "ix_user_prompt_templates_user_id",
            table_name="user_prompt_templates",
        )
    op.drop_table("user_prompt_templates")

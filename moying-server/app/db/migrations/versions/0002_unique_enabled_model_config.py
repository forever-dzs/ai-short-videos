"""Make one enabled ModelConfig per user and model type."""

from __future__ import annotations

from alembic import op

revision = "0002_unique_enabled_model_config"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            WITH ranked AS (
                SELECT
                    id,
                    row_number() OVER (
                        PARTITION BY user_id, model_type
                        ORDER BY is_default DESC, updated_at DESC, id
                    ) AS position
                FROM model_configs
                WHERE enabled AND deleted_at IS NULL
            )
            UPDATE model_configs AS config
            SET enabled = false, is_default = false
            FROM ranked
            WHERE config.id = ranked.id AND ranked.position > 1
            """
        )
        op.execute(
            """
            UPDATE model_configs
            SET is_default = enabled
            WHERE deleted_at IS NULL
            """
        )
        op.execute(
            """
            CREATE UNIQUE INDEX uq_model_configs_enabled_active
            ON model_configs(user_id, model_type)
            WHERE enabled AND deleted_at IS NULL
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS uq_model_configs_enabled_active")

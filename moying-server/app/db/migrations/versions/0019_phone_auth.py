"""Use phone numbers as the login identity."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0019_phone_auth"
down_revision = "0018_user_prompt_templates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("users")}
    if "phone" not in columns:
        op.add_column("users", sa.Column("phone", sa.String(length=20), nullable=True))

    indexes = {index["name"] for index in inspector.get_indexes("users")}
    if "uq_users_phone" not in indexes:
        op.create_index("uq_users_phone", "users", ["phone"], unique=True)

    # Existing refresh sessions must log in again with the new identity.
    op.execute(
        "UPDATE auth_sessions SET revoked_at = CURRENT_TIMESTAMP " "WHERE revoked_at IS NULL"
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    indexes = {index["name"] for index in inspector.get_indexes("users")}
    if "uq_users_phone" in indexes:
        op.drop_index("uq_users_phone", table_name="users")
    columns = {column["name"] for column in inspector.get_columns("users")}
    if "phone" in columns:
        op.drop_column("users", "phone")

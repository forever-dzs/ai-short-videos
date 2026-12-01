"""Allow phone-only users without the legacy email identity."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0020_phone_user_email_nullable"
down_revision = "0019_phone_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"]: column for column in sa.inspect(bind).get_columns("users")}
    email = columns.get("email")
    if email is None or email["nullable"]:
        return
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "email",
            existing_type=sa.String(length=255),
            nullable=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"]: column for column in sa.inspect(bind).get_columns("users")}
    email = columns.get("email")
    if email is None or not email["nullable"]:
        return

    cast_id = "id::text" if bind.dialect.name == "postgresql" else "id"
    op.execute(
        sa.text(
            "UPDATE users "
            f"SET email = 'legacy-' || {cast_id} || '@invalid.local' "
            "WHERE email IS NULL"
        )
    )
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "email",
            existing_type=sa.String(length=255),
            nullable=False,
        )

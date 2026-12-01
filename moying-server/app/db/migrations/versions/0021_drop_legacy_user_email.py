"""Remove legacy email identity fields from users."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0021_drop_legacy_user_email"
down_revision = "0020_phone_user_email_nullable"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    indexes = {index["name"] for index in inspector.get_indexes("users")}
    if "uq_users_email_lower" in indexes:
        op.drop_index("uq_users_email_lower", table_name="users")

    columns = {column["name"] for column in inspector.get_columns("users")}
    with op.batch_alter_table("users") as batch_op:
        if "email_verified_at" in columns:
            batch_op.drop_column("email_verified_at")
        if "email" in columns:
            batch_op.drop_column("email")


def downgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("users")}
    with op.batch_alter_table("users") as batch_op:
        if "email" not in columns:
            batch_op.add_column(sa.Column("email", sa.String(length=255), nullable=True))
        if "email_verified_at" not in columns:
            batch_op.add_column(
                sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True)
            )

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
    op.execute("CREATE UNIQUE INDEX uq_users_email_lower ON users (lower(email))")

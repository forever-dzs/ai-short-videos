"""Add replacement history dependency metadata."""

from __future__ import annotations

import json
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "0017_replacement_dependencies"
down_revision = "0016_replacement_history"
branch_labels = None
depends_on = None


def _payload_dict(value) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _as_datetime(value) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def _backfill_dependencies(bind) -> None:
    metadata = sa.MetaData()
    batches = sa.Table("deletion_batches", metadata, autoload_with=bind)
    episode_versions = sa.Table("episode_versions", metadata, autoload_with=bind)
    version_lookup = {
        (row.episode_id, row.version_no): row.id
        for row in bind.execute(
            sa.select(
                episode_versions.c.id,
                episode_versions.c.episode_id,
                episode_versions.c.version_no,
            )
        ).mappings()
    }
    rows = [
        dict(row)
        for row in bind.execute(
            sa.select(batches).where(
                batches.c.reason == "SYSTEM_REPLACEMENT",
                batches.c.status == "SUPERSEDED",
            )
        ).mappings()
    ]
    snapshots_by_batch: dict[object, list[dict]] = {}
    for row in rows:
        payload = _payload_dict(row.get("result_payload"))
        snapshots = [
            item for item in payload.get("episode_snapshots") or [] if isinstance(item, dict)
        ]
        snapshots_by_batch[row["id"]] = snapshots
        if row["resource_type"] != "RESET_STORYBOARD" or len(snapshots) != 1:
            continue
        snapshot = snapshots[0]
        try:
            episode_id = snapshot.get("episode_id")
            current_version = int(snapshot.get("current_version"))
        except (TypeError, ValueError):
            continue
        episode_version_id = version_lookup.get((episode_id, current_version))
        if episode_version_id is not None:
            bind.execute(
                sa.update(batches)
                .where(batches.c.id == row["id"])
                .values(episode_version_id=episode_version_id)
            )

    storyboard_rows = [row for row in rows if row["resource_type"] == "RESET_STORYBOARD"]
    split_rows = sorted(
        (row for row in rows if row["resource_type"] == "RESET_EPISODES"),
        key=lambda row: _as_datetime(row.get("requested_at")) or datetime.min,
    )
    for split in split_rows:
        old_versions = {
            version_lookup.get((snapshot.get("episode_id"), int(snapshot.get("current_version"))))
            for snapshot in snapshots_by_batch.get(split["id"], [])
            if snapshot.get("current_version") is not None
        }
        old_versions.discard(None)
        if not old_versions:
            continue
        split_at = _as_datetime(split.get("requested_at")) or datetime.min
        for storyboard in storyboard_rows:
            if storyboard.get("parent_batch_id") is not None:
                continue
            if storyboard.get("episode_version_id") not in old_versions:
                continue
            storyboard_at = _as_datetime(storyboard.get("requested_at")) or datetime.min
            if storyboard_at > split_at:
                continue
            bind.execute(
                sa.update(batches)
                .where(batches.c.id == storyboard["id"])
                .values(parent_batch_id=split["id"])
            )
            storyboard["parent_batch_id"] = split["id"]


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("deletion_batches")}
    additions = (
        ("parent_batch_id", sa.Uuid()),
        ("episode_version_id", sa.Uuid()),
    )
    for name, column_type in additions:
        if name not in columns:
            op.add_column(
                "deletion_batches",
                sa.Column(name, column_type, nullable=True),
            )
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("deletion_batches")}
    if "idx_deletion_batches_parent" not in indexes:
        op.create_index(
            "idx_deletion_batches_parent",
            "deletion_batches",
            ["parent_batch_id"],
            unique=False,
        )
    _backfill_dependencies(bind)


def downgrade() -> None:
    bind = op.get_bind()
    op.drop_index("idx_deletion_batches_parent", table_name="deletion_batches")
    if bind.dialect.name == "sqlite":
        return
    columns = {column["name"] for column in sa.inspect(bind).get_columns("deletion_batches")}
    for name in ("episode_version_id", "parent_batch_id"):
        if name in columns:
            op.drop_column("deletion_batches", name)

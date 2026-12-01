"""Add recycle bin display snapshots to deletion batches."""

from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op

revision = "0014_recycle_bin_snapshots"
down_revision = "0013_retry_resolution"
branch_labels = None
depends_on = None


def _ensure_columns(bind) -> None:
    columns = {column["name"] for column in sa.inspect(bind).get_columns("deletion_batches")}
    additions = (
        ("root_name", sa.String(255)),
        ("project_id", sa.Uuid()),
        ("project_name", sa.String(255)),
        ("thumbnail_media_object_id", sa.Uuid()),
        ("deleted_by", sa.Uuid()),
    )
    for name, column_type in additions:
        if name not in columns:
            op.add_column(
                "deletion_batches",
                sa.Column(name, column_type, nullable=True),
            )
    if "item_counts" not in columns:
        op.add_column(
            "deletion_batches",
            sa.Column(
                "item_counts",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'{}'"),
            ),
        )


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


def _first(bind, sql: str, params: dict) -> dict | None:
    row = bind.execute(sa.text(sql), params).mappings().first()
    return dict(row) if row is not None else None


def _root_snapshot(bind, resource_type: str, resource_id) -> dict:
    params = {"resource_id": resource_id}
    if resource_type == "PROJECT":
        row = _first(
            bind,
            "select name as root_name, id as project_id, name as project_name "
            "from projects where id=:resource_id",
            params,
        )
    elif resource_type == "SCRIPT":
        row = _first(
            bind,
            "select s.title as root_name, s.project_id, p.name as project_name "
            "from scripts s join projects p on p.id=s.project_id "
            "where s.id=:resource_id",
            params,
        )
    elif resource_type == "EPISODE":
        row = _first(
            bind,
            "select e.episode_no, e.title, e.project_id, p.name as project_name "
            "from episodes e join projects p on p.id=e.project_id "
            "where e.id=:resource_id",
            params,
        )
        if row:
            row["root_name"] = f"{row['episode_no']}. {row['title']}"
    elif resource_type == "SHOT":
        row = _first(
            bind,
            "select s.shot_no, s.title, s.project_id, p.name as project_name "
            "from shots s join projects p on p.id=s.project_id "
            "where s.id=:resource_id",
            params,
        )
        if row:
            row["root_name"] = row["title"] or f"镜头 {row['shot_no']}"
    elif resource_type == "ASSET":
        row = _first(
            bind,
            "select a.name as root_name, a.project_id, p.name as project_name "
            "from assets a join projects p on p.id=a.project_id "
            "where a.id=:resource_id",
            params,
        )
        thumbnail = _first(
            bind,
            "select media_object_id from asset_versions "
            "where asset_id=:resource_id and media_object_id is not null "
            "order by version_no desc limit 1",
            params,
        )
        if row and thumbnail:
            row["thumbnail_media_object_id"] = thumbnail["media_object_id"]
    elif resource_type == "VIDEO_GENERATION_BATCH":
        row = _first(
            bind,
            "select project_id from video_generation_batches where id=:resource_id",
            params,
        )
        project = _first(
            bind,
            "select name as project_name from projects where id=:project_id",
            {"project_id": row["project_id"]} if row else {},
        )
        if row:
            row["root_name"] = f"视频批次 {str(resource_id)[:8]}"
            row["project_name"] = project["project_name"] if project else None
    elif resource_type == "VIDEO_SEGMENT":
        row = _first(
            bind,
            "select vs.project_id, vs.media_object_id, vs.shot_id, "
            "s.shot_no, s.title, p.name as project_name "
            "from video_segments vs join projects p on p.id=vs.project_id "
            "left join shots s on s.id=vs.shot_id where vs.id=:resource_id",
            params,
        )
        if row:
            shot_name = row["title"] or f"镜头 {row['shot_no']}"
            row["root_name"] = shot_name
            row["thumbnail_media_object_id"] = row["media_object_id"]
    elif resource_type == "EPISODE_VIDEO":
        row = _first(
            bind,
            "select ev.project_id, ev.media_object_id, ev.episode_id, "
            "e.episode_no, e.title, p.name as project_name "
            "from episode_videos ev join projects p on p.id=ev.project_id "
            "left join episodes e on e.id=ev.episode_id where ev.id=:resource_id",
            params,
        )
        if row:
            row["root_name"] = (
                f"{row['episode_no']}. {row['title']} 整集视频"
                if row["episode_no"] is not None
                else "整集视频"
            )
            row["thumbnail_media_object_id"] = row["media_object_id"]
    else:
        row = None
    return row or {}


def _backfill_snapshots(bind) -> None:
    metadata = sa.MetaData()
    batches = sa.Table("deletion_batches", metadata, autoload_with=bind)
    rows = bind.execute(sa.select(batches)).mappings().all()
    for row in rows:
        payload = _payload_dict(row["result_payload"])
        snapshot = _root_snapshot(bind, row["resource_type"], row["resource_id"])
        counts: dict[str, int] = {}
        for item in payload.get("items") or []:
            if not isinstance(item, dict):
                continue
            resource_type = str(item.get("resource_type") or "").lower()
            if resource_type:
                counts[resource_type] = counts.get(resource_type, 0) + 1
        if not counts:
            counts = {str(row["resource_type"]).lower(): 1}
        values = {
            "root_name": snapshot.get("root_name") or f"已删除资源 {str(row['resource_id'])[:8]}",
            "project_id": snapshot.get("project_id"),
            "project_name": snapshot.get("project_name"),
            "thumbnail_media_object_id": snapshot.get("thumbnail_media_object_id"),
            "item_counts": counts,
        }
        bind.execute(sa.update(batches).where(batches.c.id == row["id"]).values(**values))


def upgrade() -> None:
    bind = op.get_bind()
    _ensure_columns(bind)
    _backfill_snapshots(bind)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return
    columns = {column["name"] for column in sa.inspect(bind).get_columns("deletion_batches")}
    for name in (
        "item_counts",
        "deleted_by",
        "thumbnail_media_object_id",
        "project_name",
        "project_id",
        "root_name",
    ):
        if name in columns:
            op.drop_column("deletion_batches", name)

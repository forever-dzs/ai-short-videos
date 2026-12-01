"""Track whether shot assets are intrinsic or manually referenced."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0015_asset_relation_source"
down_revision = "0014_recycle_bin_snapshots"
branch_labels = None
depends_on = None


def _ensure_column(bind) -> None:
    columns = {column["name"] for column in sa.inspect(bind).get_columns("shot_asset_relations")}
    if "relation_source" not in columns:
        op.add_column(
            "shot_asset_relations",
            sa.Column(
                "relation_source",
                sa.String(16),
                nullable=False,
                server_default=sa.text("'SHOT'"),
            ),
        )


def _backfill_relation_sources(bind) -> None:
    version_rows = bind.execute(
        sa.text(
            """
            SELECT shot_id, id, version_no
            FROM shot_versions
            ORDER BY shot_id, version_no
            """
        )
    ).mappings()
    initial_version_by_shot: dict[str, str] = {}
    for row in version_rows:
        initial_version_by_shot.setdefault(str(row["shot_id"]), str(row["id"]))

    relation_rows = (
        bind.execute(
            sa.text(
                """
            SELECT id, shot_id, shot_version_id, asset_id
            FROM shot_asset_relations
            """
            )
        )
        .mappings()
        .all()
    )
    baseline_assets: dict[str, set[str]] = {}
    for row in relation_rows:
        shot_id = str(row["shot_id"])
        if str(row["shot_version_id"]) == initial_version_by_shot.get(shot_id):
            baseline_assets.setdefault(shot_id, set()).add(str(row["asset_id"]))

    metadata = sa.MetaData()
    relations = sa.Table("shot_asset_relations", metadata, autoload_with=bind)
    for row in relation_rows:
        shot_id = str(row["shot_id"])
        source = (
            "SHOT" if str(row["asset_id"]) in baseline_assets.get(shot_id, set()) else "REFERENCE"
        )
        bind.execute(
            sa.update(relations).where(relations.c.id == row["id"]).values(relation_source=source)
        )


def upgrade() -> None:
    bind = op.get_bind()
    _ensure_column(bind)
    _backfill_relation_sources(bind)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return
    columns = {column["name"] for column in sa.inspect(bind).get_columns("shot_asset_relations")}
    if "relation_source" in columns:
        op.drop_column("shot_asset_relations", "relation_source")

"""Asset relation source migration backfill."""

from __future__ import annotations

import importlib

import sqlalchemy as sa

migration = importlib.import_module("app.db.migrations.versions.0015_asset_relation_source")


def test_relation_source_backfill_preserves_initial_shot_assets() -> None:
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    shot_versions = sa.Table(
        "shot_versions",
        metadata,
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("shot_id", sa.String),
        sa.Column("version_no", sa.Integer),
    )
    relations = sa.Table(
        "shot_asset_relations",
        metadata,
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("shot_id", sa.String),
        sa.Column("shot_version_id", sa.String),
        sa.Column("asset_id", sa.String),
        sa.Column("relation_source", sa.String),
    )
    metadata.create_all(engine)

    with engine.begin() as connection:
        connection.execute(
            shot_versions.insert(),
            [
                {"id": "version-1", "shot_id": "shot-1", "version_no": 1},
                {"id": "version-2", "shot_id": "shot-1", "version_no": 2},
            ],
        )
        connection.execute(
            relations.insert(),
            [
                {
                    "id": "relation-1",
                    "shot_id": "shot-1",
                    "shot_version_id": "version-1",
                    "asset_id": "asset-own",
                    "relation_source": "SHOT",
                },
                {
                    "id": "relation-2",
                    "shot_id": "shot-1",
                    "shot_version_id": "version-2",
                    "asset_id": "asset-own",
                    "relation_source": "SHOT",
                },
                {
                    "id": "relation-3",
                    "shot_id": "shot-1",
                    "shot_version_id": "version-2",
                    "asset_id": "asset-referenced",
                    "relation_source": "SHOT",
                },
            ],
        )
        migration._backfill_relation_sources(connection)
        rows = connection.execute(
            sa.select(relations.c.id, relations.c.relation_source).order_by(relations.c.id)
        ).mappings()
        values = {row["id"]: row["relation_source"] for row in rows}

    assert values == {
        "relation-1": "SHOT",
        "relation-2": "SHOT",
        "relation-3": "REFERENCE",
    }

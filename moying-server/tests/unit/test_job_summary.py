from app.utils.json import sanitize_summary


def test_asset_identifiers_are_public_but_prompt_is_not() -> None:
    summary = sanitize_summary(
        {
            "asset_id": "asset-1",
            "asset_version_id": "asset-version-1",
            "asset_type": "CHARACTER",
            "prompt": "must-not-leak",
        }
    )

    assert summary == {
        "asset_id": "asset-1",
        "asset_version_id": "asset-version-1",
        "asset_type": "CHARACTER",
    }


def test_video_job_summary_exposes_shot_scope() -> None:
    summary = sanitize_summary(
        {
            "episode_id": "episode-1",
            "shot_ids": ["shot-1"],
            "shots": [{"prompt": "must-not-leak"}],
        }
    )

    assert summary == {
        "episode_id": "episode-1",
        "shot_ids": ["shot-1"],
    }

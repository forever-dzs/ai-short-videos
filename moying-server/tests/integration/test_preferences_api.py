"""User revision preference defaults and persistence."""

from __future__ import annotations

import pytest

from tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_revision_preferences_default_to_two_and_persist(client) -> None:
    login = await register_and_login(client, "preferences@example.com")
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    initial = await client.get("/api/v1/preferences", headers=headers)
    assert initial.status_code == 200, initial.text
    data = initial.json()["data"]
    assert data["script_revision_limit"] == 2
    assert data["episode_split_revision_limit"] == 2
    assert data["storyboard_revision_limit"] == 2
    assert data["analysis_depth"] == "STANDARD"
    assert data["analysis_max_chunks"] == 5
    assert data["transient_retry_limit"] == 1
    assert data["retry_backoff_seconds"] == 15
    assert data["video_segment_strategy"] == "AUTO"
    assert data["asset_image_profile"] == "STANDARD"

    updated = await client.put(
        "/api/v1/preferences",
        headers=headers,
        json={
            "default_aspect_ratio": "16:9",
            "default_episode_count": 8,
            "default_episode_duration_sec": 120,
            "default_shot_duration_sec": 12,
            "default_duration_strategy": "FIXED",
            "script_revision_limit": 0,
            "episode_split_revision_limit": 3,
            "storyboard_revision_limit": 1,
            "analysis_depth": "DEEP",
            "analysis_max_chunks": 7,
            "transient_retry_limit": 2,
            "retry_backoff_seconds": 30,
            "video_segment_strategy": "PREFER_10S",
            "asset_image_profile": "SINGLE_VIEW",
        },
    )
    assert updated.status_code == 200, updated.text
    updated_data = updated.json()["data"]
    assert updated_data["default_aspect_ratio"] == "16:9"
    assert updated_data["default_episode_count"] == 8
    assert updated_data["default_episode_duration_sec"] == 120
    assert updated_data["default_shot_duration_sec"] == 12
    assert updated_data["default_duration_strategy"] == "FIXED"
    assert updated_data["script_revision_limit"] == 0
    assert updated_data["episode_split_revision_limit"] == 3
    assert updated_data["storyboard_revision_limit"] == 1
    assert updated_data["analysis_depth"] == "DEEP"
    assert updated_data["analysis_max_chunks"] == 7
    assert updated_data["transient_retry_limit"] == 2
    assert updated_data["video_segment_strategy"] == "PREFER_10S"

    persisted = await client.get("/api/v1/preferences", headers=headers)
    assert persisted.json()["data"]["storyboard_revision_limit"] == 1

    invalid = await client.put(
        "/api/v1/preferences",
        headers=headers,
        json={"script_revision_limit": 6},
    )
    assert invalid.status_code == 422

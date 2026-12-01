"""Video media role selections enforce single-shot frame semantics."""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from app.modules.videos.schemas import GenerateEpisodeVideoRequest


def _payload(**updates) -> dict:
    base = {
        "episode_version_id": uuid.uuid4(),
        "model_config_id": uuid.uuid4(),
        "shot_ids": [uuid.uuid4()],
        "allow_split": False,
        "aspect_ratio": "9:16",
        "generation_strategy": None,
        "prompt_override": None,
        "force_new_batch": False,
    }
    return {**base, **updates}


def test_same_first_and_last_frame_is_rejected() -> None:
    frame_id = uuid.uuid4()
    with pytest.raises(ValidationError):
        GenerateEpisodeVideoRequest.model_validate(
            _payload(
                first_frame_asset_version_id=frame_id,
                last_frame_asset_version_id=frame_id,
            )
        )


def test_last_frame_requires_first_frame() -> None:
    with pytest.raises(ValidationError):
        GenerateEpisodeVideoRequest.model_validate(
            _payload(last_frame_asset_version_id=uuid.uuid4())
        )


def test_media_roles_require_single_shot_scope() -> None:
    with pytest.raises(ValidationError):
        GenerateEpisodeVideoRequest.model_validate(
            _payload(
                shot_ids=[uuid.uuid4(), uuid.uuid4()],
                first_frame_asset_version_id=uuid.uuid4(),
            )
        )


def test_reference_images_can_be_explicitly_empty_for_text_only() -> None:
    request = GenerateEpisodeVideoRequest.model_validate(
        _payload(reference_image_asset_version_ids=[])
    )
    assert request.reference_image_asset_version_ids == []

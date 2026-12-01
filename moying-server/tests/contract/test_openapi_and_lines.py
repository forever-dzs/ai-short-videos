"""OpenAPI 信封和 800 行硬性约束。"""

from __future__ import annotations

from pathlib import Path

from app.main import app


def test_openapi_contains_unified_envelopes() -> None:
    schema = app.openapi()
    assert "/api/v1/auth/register" in schema["paths"]
    assert "/api/v1/model-configs" in schema["paths"]
    assert "/api/v1/jobs/events" in schema["paths"]
    assert "/api/v1/events/stream" in schema["paths"]
    register_schema = schema["paths"]["/api/v1/auth/register"]["post"]["responses"]["200"]
    assert register_schema["content"]["application/json"]["schema"]
    auth_properties = schema["components"]["schemas"]["UserOut"]["properties"]
    assert "phone" in auth_properties
    assert "email" not in auth_properties
    assert "phone" in schema["components"]["schemas"]["RegisterRequest"]["required"]


def test_model_config_openapi_contract() -> None:
    schema = app.openapi()
    list_response = schema["paths"]["/api/v1/model-configs"]["get"]["responses"]["200"]
    assert list_response["content"]["application/json"]["schema"]["$ref"].endswith(
        "ApiResponse_Page_ModelConfigOut__"
    )
    model_type_query = schema["paths"]["/api/v1/model-configs"]["get"]["parameters"][0]
    assert model_type_query["schema"]["anyOf"][0]["$ref"].endswith("/ModelType")
    out = schema["components"]["schemas"]["ModelConfigOut"]["properties"]
    assert "api_key_masked" in out
    assert "api_key" not in out
    assert "api_key_encrypted" not in out


def test_novel_parse_and_script_generate_exclude_page_independent_defaults() -> None:
    schemas = app.openapi()["components"]["schemas"]
    assert "target_episode_duration_sec" not in schemas["ParseNovelRequest"]["properties"]
    assert "aspect_ratio" not in schemas["ParseNovelRequest"]["properties"]
    assert "target_duration_sec" not in schemas["GenerateScriptRequest"]["properties"]
    assert "aspect_ratio" not in schemas["GenerateScriptRequest"]["properties"]


def test_script_episode_count_is_stored_and_not_supplied_to_split() -> None:
    schemas = app.openapi()["components"]["schemas"]
    assert "episode_count" in schemas["ScriptOut"]["properties"]
    assert "episode_count" not in schemas["SplitEpisodesRequest"]["properties"]
    assert "reset_downstream" in schemas["SplitEpisodesRequest"]["properties"]
    assert "target_duration_sec" not in schemas["SplitEpisodesRequest"]["properties"]


def test_storyboard_split_supports_downstream_reset() -> None:
    schemas = app.openapi()["components"]["schemas"]
    assert "reset_downstream" in schemas["SplitShotsRequest"]["properties"]


def test_stage2_openapi_frozen_dtos() -> None:
    schemas = app.openapi()["components"]["schemas"]
    overview = schemas["ProjectOverview"]["properties"]
    assert "project_id" in overview
    assert "cost_by_currency" in overview
    assert "cost_total" not in overview
    ticket = schemas["NovelUploadTicket"]["properties"]
    assert set(ticket) == {
        "novel_id",
        "media_object_id",
        "upload_url",
        "upload_method",
        "upload_headers",
        "expires_at",
    }
    cost_summary = schemas["CostSummaryOut"]["properties"]
    assert "from" in cost_summary
    assert "by_currency" in cost_summary
    script_request = schemas["SaveScriptRequest"]["properties"]
    assert set(script_request) == {"base_version", "content_markdown"}


def test_stage3_openapi_contracts() -> None:
    schema = app.openapi()
    assert "/api/v1/episodes/{episode_id}/split-shots" in schema["paths"]
    assert "/api/v1/episodes/{episode_id}/shots" in schema["paths"]
    assert "/api/v1/shots/{shot_id}" in schema["paths"]
    assert "/api/v1/assets" in schema["paths"]
    assert "/api/v1/assets/export" in schema["paths"]
    components = schema["components"]["schemas"]
    shot = components["ShotOut"]["properties"]
    assert "source_episode_version_id" not in shot
    assert "review_status" in shot
    version = components["ShotVersionOut"]["properties"]
    assert "source_episode_version_id" in version
    assert "content_hash" in version
    asset = components["AssetOut"]["properties"]
    assert "script_title" in asset
    assert "reference_count" in asset
    assert "current_version_id" in asset


def test_stage4_openapi_contracts() -> None:
    schema = app.openapi()
    for path in (
        "/api/v1/projects/{project_id}/videos",
        "/api/v1/episodes/{episode_id}/generate-video",
        "/api/v1/video-batches/{batch_id}",
        "/api/v1/video-batches/{batch_id}/segments",
        "/api/v1/video-batches/{batch_id}/compose",
        "/api/v1/video-segments/{segment_id}",
        "/api/v1/videos/{video_id}",
        "/api/v1/videos/{video_id}/download",
    ):
        assert path in schema["paths"]
    components = schema["components"]["schemas"]
    segment = components["VideoSegmentOut"]["properties"]
    assert "name" in segment and "thumbnail_url" in segment and "preview_url" in segment
    episode_video = components["EpisodeVideoOut"]["properties"]
    assert {"name", "aspect_ratio", "thumbnail_url", "downloadable"}.issubset(episode_video)
    request = components["GenerateEpisodeVideoRequest"]
    assert {"episode_version_id", "model_config_id", "aspect_ratio"}.issubset(
        set(request["required"])
    )
    assert request["properties"]["force_new_batch"]["default"] is False
    assert "resource_type" in components["SegmentVideoLibraryItem"]["properties"]
    assert "resource_type" in components["EpisodeVideoLibraryItem"]["properties"]


def test_stage5_openapi_contracts() -> None:
    schema = app.openapi()
    assert "/api/v1/resources/batch-delete" in schema["paths"]
    assert "/api/v1/video-batches/{batch_id}" in schema["paths"]
    job_params = {item["name"] for item in schema["paths"]["/api/v1/jobs"]["get"]["parameters"]}
    assert {
        "status",
        "job_type",
        "project_id",
        "failed_only",
        "created_from",
        "created_to",
    }.issubset(job_params)
    components = schema["components"]["schemas"]
    delete_result = components["DeleteResult"]["properties"]
    assert {
        "parent_resource_id",
        "cascade",
        "pending_reason",
        "deletion_batch_id",
    }.issubset(delete_result)
    batch_delete = components["BatchDeleteResult"]["properties"]
    assert set(batch_delete) == {"items", "summary"}
    batch_job = components["BatchJobResult"]["properties"]
    assert batch_job["items"]["type"] == "array"


def test_python_files_do_not_exceed_hard_limit() -> None:
    root = Path(__file__).resolve().parents[2] / "app"
    violations = []
    for path in root.rglob("*.py"):
        count = len(path.read_text(encoding="utf-8").splitlines())
        if count > 800:
            violations.append((str(path), count))
    assert violations == []

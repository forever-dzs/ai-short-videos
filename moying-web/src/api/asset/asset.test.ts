import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  batchDeleteAssetImages,
  completeAssetImageUpload,
  createAssetImageUpload,
  deleteAssetImage,
  generateAssetImage,
} from "@/api/asset";
import { post, request, uploadToPresignedUrl } from "@/http";

vi.mock("@/http", () => ({
  createIdempotencyKey: () => "test-key",
  get: vi.fn(),
  getBlob: vi.fn(),
  post: vi.fn(),
  request: vi.fn(),
  uploadToPresignedUrl: vi.fn(),
}));

describe("generateAssetImage", () => {
  beforeEach(() => {
    vi.mocked(post).mockReset();
    vi.mocked(post).mockResolvedValue({
      job_id: "job-1",
      status: "PENDING",
      accepted_at: "2026-01-01T00:00:00Z",
    });
    vi.mocked(uploadToPresignedUrl).mockReset();
  });

  it("uses the backend asset image contract and an idempotency key", async () => {
    await generateAssetImage("asset-1", {
      model_config_id: "model-1",
      prompt: "角色正面全身设定",
      force_new_version: false,
    });

    expect(post).toHaveBeenCalledWith(
      "/assets/asset-1/generate-image",
      {
        model_config_id: "model-1",
        prompt: "角色正面全身设定",
        force_new_version: false,
      },
      { headers: { "Idempotency-Key": "test-key" } },
    );
  });

  it("deletes only the asset image through the dedicated endpoint", async () => {
    vi.mocked(request).mockResolvedValue({
      asset_id: "asset-1",
      status: "DELETED",
      message: "资产图片已删除，可重新生成",
    });

    await deleteAssetImage("asset-1");

    expect(request).toHaveBeenCalledWith({
      method: "DELETE",
      url: "/assets/asset-1/image",
    });
  });

  it("batch deletes asset images with one idempotency key", async () => {
    vi.mocked(post).mockResolvedValue({
      items: [],
      summary: {
        total_count: 0,
        deleted_count: 0,
        rejected_count: 0,
        media_deleted: 0,
      },
    });

    await batchDeleteAssetImages(["asset-1", "asset-2"]);

    expect(post).toHaveBeenCalledWith(
      "/assets/batch-delete-images",
      { asset_ids: ["asset-1", "asset-2"] },
      { headers: { "Idempotency-Key": "test-key" } },
    );
  });

  it("initializes presigned uploads with an idempotency key", async () => {
    vi.mocked(post).mockResolvedValue({
      asset_id: "asset-1",
      asset_version_id: "version-1",
      media_object_id: "media-1",
      upload_url: "http://minio/upload",
      upload_method: "PUT",
      upload_headers: { "Content-Type": "image/png" },
      expires_at: "2026-01-01T00:15:00Z",
    });

    await createAssetImageUpload({
      project_id: "project-1",
      source_script_id: "script-1",
      asset_type: "SCENE",
      name: "雪景",
      description: "用户上传的场景参考图",
      metadata: {},
      filename: "雪景.png",
      content_type: "image/png",
      size_bytes: 128,
    });

    expect(post).toHaveBeenCalledWith(
      "/assets/image-uploads",
      expect.objectContaining({
        project_id: "project-1",
        source_script_id: "script-1",
        filename: "雪景.png",
      }),
      { headers: { "Idempotency-Key": "test-key" } },
    );
  });

  it("completes an uploaded image with its media binding", async () => {
    vi.mocked(post).mockResolvedValue({ id: "asset-1" });

    await completeAssetImageUpload("asset-1", {
      media_object_id: "media-1",
      size_bytes: 128,
      content_type: "image/png",
    });

    expect(post).toHaveBeenCalledWith(
      "/assets/image-uploads/asset-1/complete",
      {
        media_object_id: "media-1",
        size_bytes: 128,
        content_type: "image/png",
      },
      { headers: { "Idempotency-Key": "test-key" } },
    );
  });
});

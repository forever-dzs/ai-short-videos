import { beforeEach, describe, expect, it, vi } from "vitest";
import { batchDeleteResources, restoreResource } from "@/api/resource";
import { post } from "@/http";

vi.mock("@/http", () => ({
  createIdempotencyKey: () => "test-key",
  post: vi.fn(),
}));

const response = {
  items: [],
  summary: {
    total_count: 0,
    deleted_count: 0,
    rejected_count: 0,
    pending_count: 0,
  },
};

describe("batchDeleteResources", () => {
  beforeEach(() => {
    vi.mocked(post).mockReset();
    vi.mocked(post).mockResolvedValue(response);
  });

  it("deduplicates items and sends one Idempotency-Key", async () => {
    await batchDeleteResources({
      items: [
        { resource_type: "ASSET", resource_id: "asset-1" },
        { resource_type: "ASSET", resource_id: "asset-1" },
        { resource_type: "PROJECT", resource_id: "project-1" },
      ],
    });

    expect(post).toHaveBeenCalledWith(
      "/resources/batch-delete",
      {
        items: [
          { resource_type: "ASSET", resource_id: "asset-1" },
          { resource_type: "PROJECT", resource_id: "project-1" },
        ],
      },
      { headers: { "Idempotency-Key": "test-key" } },
    );
  });

  it("rejects more than 100 unique items before sending", async () => {
    const items = Array.from({ length: 101 }, (_, index) => ({
      resource_type: "VIDEO_SEGMENT" as const,
      resource_id: `segment-${index}`,
    }));

    await expect(batchDeleteResources({ items })).rejects.toMatchObject({
      code: "VALIDATION_ERROR",
      retryable: false,
    });
    expect(post).not.toHaveBeenCalled();
  });

  it("uses the resource-specific restore endpoint", async () => {
    vi.mocked(post).mockResolvedValue({
      resource_type: "SHOT",
      resource_id: "shot-1",
      status: "RESTORED",
      restored_at: "2026-01-01T00:00:00Z",
      error_code: null,
      message: "已恢复",
    });
    await restoreResource("SHOT", "shot-1");
    expect(post).toHaveBeenCalledWith(
      "/shots/shot-1/restore",
      undefined,
      { headers: { "Idempotency-Key": "test-key" } },
    );
  });
});

import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  batchPermanentlyDeleteRecycleBin,
  permanentlyDeleteRecycleBinItem,
} from "@/api/recycleBin";
import { post, request } from "@/http";

vi.mock("@/http", () => ({
  createIdempotencyKey: () => "test-key",
  get: vi.fn(),
  post: vi.fn(),
  request: vi.fn(),
}));

describe("recycle bin permanent deletion", () => {
  beforeEach(() => {
    vi.mocked(post).mockReset();
    vi.mocked(request).mockReset();
  });

  it("uses the single permanent delete endpoint", async () => {
    vi.mocked(request).mockResolvedValue({ status: "DELETED" });

    await permanentlyDeleteRecycleBinItem("batch-1");

    expect(request).toHaveBeenCalledWith({
      method: "DELETE",
      url: "/resources/recycle-bin/batch-1",
    });
  });

  it("sends permanent batch deletion with an idempotency key", async () => {
    vi.mocked(post).mockResolvedValue({
      items: [],
      summary: { total_count: 0, deleted_count: 0, rejected_count: 0 },
    });

    await batchPermanentlyDeleteRecycleBin({
      batch_ids: ["batch-1", "batch-2"],
    });

    expect(post).toHaveBeenCalledWith(
      "/resources/recycle-bin/batch-delete",
      { batch_ids: ["batch-1", "batch-2"] },
      { headers: { "Idempotency-Key": "test-key" } },
    );
  });
});

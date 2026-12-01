import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  deleteReplacementHistory,
  getReplacementHistory,
  restoreReplacementHistory,
} from "@/api/replacement";
import { get, post, request } from "@/http";

vi.mock("@/http", () => ({
  createIdempotencyKey: () => "test-key",
  get: vi.fn(),
  post: vi.fn(),
  request: vi.fn(),
}));

describe("replacement history API", () => {
  beforeEach(() => {
    vi.mocked(get).mockReset();
    vi.mocked(post).mockReset();
    vi.mocked(request).mockReset();
  });

  it("loads replacement history scoped to an episode", async () => {
    vi.mocked(get).mockResolvedValue({ items: [], total: 0, page: 1, page_size: 50 });

    await getReplacementHistory("project-1", {
      script_id: "script-1",
      episode_id: "episode-1",
      page: 1,
      page_size: 50,
    });

    expect(get).toHaveBeenCalledWith(
      "/projects/project-1/replacement-history",
      {
        script_id: "script-1",
        episode_id: "episode-1",
        page: 1,
        page_size: 50,
      },
    );
  });

  it("restores a replacement batch with an idempotency key", async () => {
    vi.mocked(post).mockResolvedValue({
      restored_batch_id: "batch-1",
      archived_current_batch_id: "batch-2",
      message: "已恢复历史版本",
    });

    await restoreReplacementHistory("batch-1");

    expect(post).toHaveBeenCalledWith(
      "/replacement-history/batch-1/restore",
      undefined,
      { headers: { "Idempotency-Key": "test-key" } },
    );
  });

  it("permanently deletes one archived replacement batch", async () => {
    vi.mocked(request).mockResolvedValue({
      batch_id: "batch-1",
      deleted_batch_count: 2,
      message: "历史版本已永久删除",
    });

    await deleteReplacementHistory("batch-1");

    expect(request).toHaveBeenCalledWith({
      method: "DELETE",
      url: "/replacement-history/batch-1",
    });
  });
});

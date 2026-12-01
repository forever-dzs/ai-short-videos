import { beforeEach, describe, expect, it, vi } from "vitest";
import { generateEpisodeVideo } from "@/api/episode";
import { post } from "@/http";

vi.mock("@/http", () => ({
  createIdempotencyKey: () => "test-key",
  get: vi.fn(),
  post: vi.fn(),
  request: vi.fn(),
}));

describe("generateEpisodeVideo", () => {
  beforeEach(() => {
    vi.mocked(post).mockReset();
    vi.mocked(post).mockResolvedValue({
      job_id: "job-1",
      status: "PENDING",
      accepted_at: "2026-01-01T00:00:00Z",
    });
  });

  it("uses the episode video contract and an idempotency key", async () => {
    const payload = {
      episode_version_id: "episode-version-1",
      model_config_id: "model-1",
      shot_ids: ["shot-1"],
      allow_split: false,
      aspect_ratio: "9:16" as const,
      generation_strategy: null,
      prompt_override: null,
      force_new_batch: false,
    };

    await generateEpisodeVideo("episode-1", payload);

    expect(post).toHaveBeenCalledWith(
      "/episodes/episode-1/generate-video",
      payload,
      { headers: { "Idempotency-Key": "test-key" } },
    );
  });
});

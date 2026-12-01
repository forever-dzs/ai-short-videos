import { describe, expect, it, vi } from "vitest";
import { getEpisodeVersions } from "@/api/episode";
import { resolveEpisodeConflict } from "@/pages/episodeDetail/components/resolveEpisodeConflict";

vi.mock("@/api/episode", () => ({
  getEpisodeVersions: vi.fn(),
}));

describe("resolveEpisodeConflict", () => {
  it("uses the server current version instead of the highest historical version", async () => {
    vi.mocked(getEpisodeVersions).mockResolvedValue([
      {
        id: "version-5",
        episode_id: "episode-1",
        version: 5,
        content_markdown: "# historical",
        content_json: {},
        content_hash: "hash-5",
        target_duration_sec: 60,
        source_script_version_id: null,
        created_at: "2026-11-29T09:20:07Z",
      },
      {
        id: "version-4",
        episode_id: "episode-1",
        version: 4,
        content_markdown: "# current",
        content_json: {},
        content_hash: "hash-4",
        target_duration_sec: 60,
        source_script_version_id: null,
        created_at: "2026-11-28T06:46:10Z",
      },
    ]);

    const result = await resolveEpisodeConflict(
      "episode-1",
      "# draft",
      {
        code: "VERSION_CONFLICT",
        message: "内容已在其他位置更新",
        retryable: false,
        details: { current_version: 4 },
      },
      3,
    );

    expect(result).toEqual({
      draft: "# draft",
      latest: "# current",
      latestVersion: 4,
    });
  });
});

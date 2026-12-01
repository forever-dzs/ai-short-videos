import { describe, expect, it } from "vitest";
import type { EpisodeVersion } from "@/interface/episode";
import { selectCurrentEpisodeVersion } from "@/pages/episodeDetail/components/selectCurrentEpisodeVersion";

const version = (number: number): EpisodeVersion => ({
  id: `version-${number}`,
  episode_id: "episode-1",
  version: number,
  content_markdown: `# v${number}`,
  content_json: {},
  content_hash: `hash-${number}`,
  target_duration_sec: 60,
  source_script_version_id: null,
  created_at: "2026-11-29T00:00:00Z",
});

describe("selectCurrentEpisodeVersion", () => {
  it("selects the server current version instead of the highest historical version", () => {
    const selected = selectCurrentEpisodeVersion(
      [version(5), version(4), version(3)],
      4,
    );

    expect(selected?.version).toBe(4);
    expect(selected?.content_markdown).toBe("# v4");
  });
});

import { describe, expect, it } from "vitest";
import type { Episode } from "@/interface/episode";
import type { Script } from "@/interface/script";
import {
  episodeEntryPath,
  projectEntryPath,
} from "@/pages/project/flowNavigation";

const script = {
  id: "script-1",
  status: "READY",
} as Script;

const episode = (overrides: Partial<Episode>): Episode =>
  ({
    id: "episode-1",
    episode_no: 1,
    shot_total: 0,
    video_shot_total: 0,
    video_shot_completed: 0,
    video_segment_total: 0,
    video_segment_completed: 0,
    ...overrides,
  }) as Episode;

describe("project flow navigation", () => {
  it("returns to project creation when no script exists", () => {
    expect(projectEntryPath("project-1", undefined, [])).toBe(
      "/projects/new?projectId=project-1",
    );
  });

  it.each(["DRAFT", "GENERATING", "FAILED"] as const)(
    "returns to project creation for a %s script",
    (status) => {
      expect(
        projectEntryPath("project-1", { ...script, status }, []),
      ).toBe("/projects/new?projectId=project-1");
    },
  );

  it("opens script preview before episodes are created", () => {
    expect(projectEntryPath("project-1", script, [])).toBe(
      "/projects/project-1/scripts/script-1",
    );
  });

  it("opens the episode cards page whenever episodes exist without an active split", () => {
    expect(
      projectEntryPath("project-1", script, [
        episode({ id: "episode-1", shot_total: 2 }),
        episode({ id: "episode-2", shot_total: 0 }),
      ]),
    ).toBe("/projects/project-1/scripts/script-1/episodes");
    expect(
      projectEntryPath("project-1", script, [
        episode({
          id: "episode-1",
          shot_total: 2,
          video_shot_total: 2,
          video_shot_completed: 2,
        }),
      ]),
    ).toBe("/projects/project-1/scripts/script-1/episodes");
  });

  it("returns to script preview while episode splitting is running", () => {
    expect(
      projectEntryPath(
        "project-1",
        script,
        [episode({ id: "episode-1", shot_total: 0 })],
        true,
      ),
    ).toBe("/projects/project-1/scripts/script-1");
  });

  it("keeps the project card on the script page while episode splitting is active", () => {
    expect(
      projectEntryPath(
        "project-1",
        script,
        [episode({ id: "episode-1", shot_total: 3 })],
        true,
      ),
    ).toBe("/projects/project-1/scripts/script-1");
  });

  it("opens episode preview until storyboard is generated", () => {
    expect(episodeEntryPath(episode({ shot_total: 0 }))).toBe(
      "/episodes/episode-1",
    );
    expect(episodeEntryPath(episode({ shot_total: 4 }))).toBe(
      "/episodes/episode-1/storyboard",
    );
  });

  it("opens episode preview while storyboard generation is active", () => {
    expect(
      episodeEntryPath(episode({ shot_total: 4 }), true),
    ).toBe("/episodes/episode-1");
    expect(
      episodeEntryPath(episode({ shot_total: 0 }), true),
    ).toBe("/episodes/episode-1");
  });
});

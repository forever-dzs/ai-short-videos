// Episode detail resumes active storyboard jobs after a page reload.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App } from "antd";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { getActiveJobs, getJob } from "@/api/job";
import type { EpisodeDetail, EpisodeVersion } from "@/interface/episode";
import type { Job } from "@/interface/job";
import EpisodeDetailPage from "@/pages/episodeDetail";

vi.mock("@/api/episode", () => ({
  getEpisode: vi.fn(),
  getEpisodeVersions: vi.fn(),
  saveEpisode: vi.fn(),
  splitEpisodeShots: vi.fn(),
}));
vi.mock("@/api/script", () => ({
  getScript: vi.fn(),
}));
vi.mock("@/api/job", () => ({
  getActiveJobs: vi.fn(),
  getJob: vi.fn(),
}));
vi.mock("@/events", () => ({
  eventBus: {
    subscribe: vi.fn(() => () => undefined),
  },
}));

const episode = {
  id: "episode-1",
  script_id: "script-1",
  episode_no: 1,
  title: "Test episode",
  target_duration_sec: 90,
  current_version: 1,
  status: "READY",
  shot_total: 0,
  video_shot_total: 0,
  video_shot_completed: 0,
  video_segment_total: 0,
  video_segment_completed: 0,
  episode_video_total: 0,
  progress: null,
  source_script_version_id: "script-version-1",
  content_markdown: "# Episode",
  content_json: {},
  content_hash: "hash",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
} as EpisodeDetail;

const version = {
  id: "version-1",
  episode_id: "episode-1",
  version: 1,
  content_markdown: "# Episode",
  content_json: {},
  content_hash: "hash",
  target_duration_sec: 90,
  source_script_version_id: "script-version-1",
  created_at: "2026-01-01T00:00:00Z",
} as EpisodeVersion;

const activeJob = {
  id: "job-1",
  project_id: "project-1",
  job_type: "STORYBOARD_SPLIT",
  status: "RUNNING",
  progress: 10,
  stage: "Reading episode",
  waiting_reason: null,
  attempt_no: 1,
  max_attempts: 3,
  parent_job_id: null,
  retryable: false,
  has_retry_child: false,
  retry_child_job_id: null,
  input_summary: { episode_id: "episode-1" },
  error_code: null,
  error_message: null,
  created_at: "2026-01-01T00:00:00Z",
  started_at: "2026-01-01T00:00:01Z",
  finished_at: null,
} as Job;

describe("EpisodeDetailPage active job polling", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getActiveJobs).mockResolvedValue([activeJob]);
    vi.mocked(getJob).mockResolvedValue(activeJob);
  });

  it("discovers the active job and starts job polling without local storage state", async () => {
    const episodeApi = await import("@/api/episode");
    vi.mocked(episodeApi.getEpisode).mockResolvedValue(episode);
    vi.mocked(episodeApi.getEpisodeVersions).mockResolvedValue([version]);
    const scriptApi = await import("@/api/script");
    vi.mocked(scriptApi.getScript).mockResolvedValue({
      id: "script-1",
      project_id: "project-1",
    } as never);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <App>
          <MemoryRouter initialEntries={["/episodes/episode-1"]}>
            <Routes>
              <Route
                path="/episodes/:episodeId"
                element={<EpisodeDetailPage />}
              />
            </Routes>
          </MemoryRouter>
        </App>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(getActiveJobs).toHaveBeenCalledWith({ episode_id: "episode-1" });
    });
    await waitFor(() => {
      expect(getJob).toHaveBeenCalledWith("job-1", expect.any(AbortSignal));
    });
    expect(screen.getByText("Reading episode")).toBeInTheDocument();
  });
});

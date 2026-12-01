import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Project } from "@/interface/project";
import { ProjectCard } from "@/pages/project/components/ProjectCard";

const project: Project = {
  id: "project-1",
  name: "Test Project",
  description: null,
  status: "ACTIVE",
  novel_name: null,
  episode_total: 8,
  episode_completed: 1,
  storyboard_episode_completed: 1,
  shot_total: 4,
  video_shot_total: 4,
  video_shot_completed: 1,
  video_segment_total: 1,
  video_segment_completed: 1,
  episode_video_total: 0,
  asset_total: 0,
  progress: 3.13,
  cost_by_currency: [
    {
      currency: "CNY",
      amount: 128.5,
      estimated_amount: 28.5,
      provider_reported_amount: 100,
    },
  ],
  created_at: "2026-11-28T00:00:00Z",
  updated_at: "2026-11-28T00:00:00Z",
  deleted_at: null,
};

describe("ProjectCard", () => {
  it("shows storyboard and shot video progress as separate stages", () => {
    render(
      <ProjectCard
        project={project}
        selectionMode={false}
        selected={false}
        onToggle={vi.fn()}
        onOpen={vi.fn()}
      />,
    );

    expect(screen.getByText("3.13%")).toBeInTheDocument();
    expect(screen.getByText(/分镜 1\/8 集/)).toBeInTheDocument();
    expect(screen.getByText(/镜头视频 1\/4/)).toBeInTheDocument();
    expect(screen.queryByText(/CNY|¥/)).not.toBeInTheDocument();
  });
});

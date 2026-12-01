import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Project } from "@/interface/project";
import { ProjectKpi } from "@/pages/project/components/ProjectKpi";

const project = {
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
  asset_total: 2,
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
} as Project;

describe("ProjectKpi", () => {
  it("shows project progress totals without cost fields", () => {
    render(<ProjectKpi projects={[project]} />);

    expect(screen.getByText("项目总数")).toBeInTheDocument();
    expect(screen.getByText("分镜总数")).toBeInTheDocument();
    expect(screen.queryByText(/成本|费用|CNY|¥/)).not.toBeInTheDocument();
  });
});

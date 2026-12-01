import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { JobStats } from "@/interface/job";
import { JobKpi } from "@/pages/job/components/JobKpi";

const stats = {
  total_count: 12,
  running_count: 2,
  queued_count: 1,
  pending_count: 3,
  waiting_provider_count: 1,
  waiting_review_count: 1,
  failed_today_count: 4,
  today_cost: {
    by_currency: [
      {
        currency: "CNY",
        amount: 128.5,
        estimated_amount: 28.5,
        provider_reported_amount: 100,
      },
    ],
  },
} as JobStats;

describe("JobKpi", () => {
  it("shows task counters without cost figures", () => {
    render(<JobKpi stats={stats} loading={false} error={null} />);

    expect(screen.getByText("全部任务")).toBeInTheDocument();
    expect(screen.getByText("待处理失败")).toBeInTheDocument();
    expect(screen.queryByText(/成本|费用|CNY|¥/)).not.toBeInTheDocument();
  });
});

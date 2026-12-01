import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App } from "antd";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";
import {
  getReplacementHistory,
  restoreReplacementHistory,
} from "@/api/replacement";
import { ReplacementHistoryDrawer } from "@/components/replacement/ReplacementHistoryDrawer";

vi.mock("@/api/replacement", () => ({
  getReplacementHistory: vi.fn(),
  restoreReplacementHistory: vi.fn(),
}));

beforeAll(() => {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
  const original = window.getComputedStyle.bind(window);
  vi.spyOn(window, "getComputedStyle").mockImplementation((element) =>
    original(element),
  );
});

describe("ReplacementHistoryDrawer", () => {
  it("shows archived replacement batches and the recycle-bin boundary", async () => {
    vi.mocked(getReplacementHistory).mockResolvedValue({
      items: [
        {
          batch_id: "batch-1",
          kind: "RESET_STORYBOARD",
          root_name: "第 01 集 · 客厅对峙 · 旧分镜",
          project_id: "project-1",
          script_id: "script-1",
          episode_id: "episode-1",
          parent_batch_id: null,
          created_at: "2026-11-29T08:00:00Z",
          purge_after: "2026-12-06T08:00:00Z",
          remaining_seconds: 6 * 24 * 3600,
          item_counts: { shot: 2, asset: 1 },
          source_job_id: "job-1",
          dependent_count: 1,
          restorable: true,
          blocked_reason: null,
        },
      ],
      total: 1,
      page: 1,
      page_size: 50,
    });
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <App>
          <ReplacementHistoryDrawer
            projectId="project-1"
            scriptId="script-1"
            episodeId="episode-1"
            open
            onClose={vi.fn()}
          />
        </App>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("第 01 集 · 客厅对峙 · 旧分镜")).toBeInTheDocument();
    expect(screen.getByText("重新分镜")).toBeInTheDocument();
    expect(screen.getByText("分镜 2 · 独占资产 1")).toBeInTheDocument();
    expect(
      screen.getByText("系统替换记录独立保留 7 天，不计入回收站。"),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /删除/ })).toBeInTheDocument();
  });

  it("shows a warning toast instead of a global modal for cross-version restore", async () => {
    vi.mocked(getReplacementHistory).mockResolvedValue({
      items: [
        {
          batch_id: "batch-1",
          kind: "RESET_STORYBOARD",
          root_name: "第 01 集 · 客厅对峙 · 旧分镜",
          project_id: "project-1",
          script_id: "script-1",
          episode_id: "episode-1",
          parent_batch_id: null,
          created_at: "2026-11-29T08:00:00Z",
          purge_after: "2026-12-06T08:00:00Z",
          remaining_seconds: 6 * 24 * 3600,
          item_counts: { shot: 2 },
          source_job_id: "job-1",
          dependent_count: 0,
          restorable: true,
          blocked_reason: null,
        },
      ],
      total: 1,
      page: 1,
      page_size: 50,
    });
    vi.mocked(restoreReplacementHistory).mockRejectedValue({
      code: "REPLACEMENT_VERSION_CONFLICT",
      message: "请先恢复原剧集版本！",
      retryable: false,
    });
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <App>
          <ReplacementHistoryDrawer
            projectId="project-1"
            scriptId="script-1"
            open
            onClose={vi.fn()}
          />
        </App>
      </QueryClientProvider>,
    );

    fireEvent.click(await screen.findByRole("button", { name: /恢复/ }));
    fireEvent.click(await screen.findByRole("button", { name: "恢复并切换" }));

    await waitFor(() =>
      expect(screen.getByText("请先恢复原剧集版本！")).toBeInTheDocument(),
    );
  });

  it("disables restore while the current project has active jobs", async () => {
    vi.mocked(getReplacementHistory).mockResolvedValue({
      items: [
        {
          batch_id: "batch-1",
          kind: "RESET_STORYBOARD",
          root_name: "第 01 集 · 旧分镜",
          project_id: "project-1",
          script_id: "script-1",
          episode_id: "episode-1",
          parent_batch_id: null,
          created_at: "2026-11-29T08:00:00Z",
          purge_after: "2026-12-06T08:00:00Z",
          remaining_seconds: 6 * 24 * 3600,
          item_counts: { shot: 2 },
          source_job_id: "job-1",
          dependent_count: 0,
          restorable: true,
          blocked_reason: null,
        },
      ],
      total: 1,
      page: 1,
      page_size: 50,
    });
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <App>
          <ReplacementHistoryDrawer
            projectId="project-1"
            scriptId="script-1"
            hasActiveJobs
            open
            onClose={vi.fn()}
          />
        </App>
      </QueryClientProvider>,
    );

    const restoreButton = await screen.findByRole("button", { name: /恢复/ });
    expect(restoreButton).toBeDisabled();
    fireEvent.mouseEnter(restoreButton.parentElement as HTMLElement);
    expect(
      await screen.findByText(
        "当前有正在进行中的任务，请等待任务完成后执行恢复操作",
      ),
    ).toBeInTheDocument();
  });

  it("renders grouped child histories without missing-key warnings", async () => {
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    vi.mocked(getReplacementHistory).mockResolvedValue({
      items: [
        {
          batch_id: "split-batch",
          kind: "RESET_EPISODES",
          root_name: "冬恋 · 旧分集下游",
          project_id: "project-1",
          script_id: "script-1",
          episode_id: null,
          parent_batch_id: null,
          created_at: "2026-11-29T08:00:00Z",
          purge_after: "2026-12-06T08:00:00Z",
          remaining_seconds: 6 * 24 * 3600,
          item_counts: { shot: 7 },
          source_job_id: "job-1",
          dependent_count: 1,
          restorable: true,
          blocked_reason: null,
        },
        {
          batch_id: "storyboard-batch",
          kind: "RESET_STORYBOARD",
          root_name: "第 02 集 · 上门 · 旧分镜",
          project_id: "project-1",
          script_id: "script-1",
          episode_id: "episode-2",
          parent_batch_id: "split-batch",
          created_at: "2026-11-29T07:00:00Z",
          purge_after: "2026-12-06T07:00:00Z",
          remaining_seconds: 5 * 24 * 3600,
          item_counts: { shot: 7, asset: 16 },
          source_job_id: "job-2",
          dependent_count: 0,
          restorable: true,
          blocked_reason: null,
        },
      ],
      total: 2,
      page: 1,
      page_size: 50,
    });
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <App>
          <ReplacementHistoryDrawer
            projectId="project-1"
            scriptId="script-1"
            open
            onClose={vi.fn()}
          />
        </App>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("剧集版本组")).toBeInTheDocument();
    expect(screen.getByText("第 02 集 · 上门 · 旧分镜")).toBeInTheDocument();
    expect(
      errorSpy.mock.calls.some((arguments_) =>
        String(arguments_[0]).includes('unique "key"'),
      ),
    ).toBe(false);
    errorSpy.mockRestore();
  });
});

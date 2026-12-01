import {
  DeleteOutlined,
  HistoryOutlined,
  RollbackOutlined,
} from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  Drawer,
  List,
  Skeleton,
  Space,
  Tag,
  Tooltip,
} from "antd";
import {
  deleteReplacementHistory,
  getReplacementHistory,
  restoreReplacementHistory,
} from "@/api/replacement";
import type { ReplacementHistoryItem } from "@/interface/replacement";
import { groupReplacementHistory } from "@/components/replacement/groupReplacementHistory";
import { getErrorMessage, isApiError } from "@/utils/errorCode";
import { formatDateTime } from "@/utils/format";
import "@/components/replacement/ReplacementHistoryDrawer.css";

const KIND_LABELS: Record<ReplacementHistoryItem["kind"], string> = {
  RESET_STORYBOARD: "重新分镜",
  RESET_EPISODES: "重新分集",
};

const COUNT_LABELS: Record<string, string> = {
  shot: "分镜",
  asset: "独占资产",
  video_generation_batch: "视频批次",
  video_segment: "视频片段",
  episode_video: "整集视频",
};

const formatCounts = (counts: Record<string, number>): string =>
  Object.entries(counts)
    .filter(([, count]) => count > 0)
    .map(([key, count]) => `${COUNT_LABELS[key] ?? key} ${count}`)
    .join(" · ") || "无下游资源";

const formatRemaining = (seconds: number | null): string => {
  if (seconds === null) return "按默认策略";
  if (seconds <= 0) return "已到期";
  const hours = Math.max(1, Math.ceil(seconds / 3600));
  if (hours < 24) return `剩余 ${hours} 小时`;
  return `剩余 ${Math.ceil(hours / 24)} 天`;
};

interface ReplacementHistoryDrawerProps {
  projectId: string;
  scriptId?: string | null;
  episodeId?: string | null;
  hasActiveJobs?: boolean;
  activeJobsLoading?: boolean;
  open: boolean;
  onClose: () => void;
  onRestored?: () => void;
}

export const ReplacementHistoryDrawer = ({
  projectId,
  scriptId,
  episodeId,
  hasActiveJobs = false,
  activeJobsLoading = false,
  open,
  onClose,
  onRestored,
}: ReplacementHistoryDrawerProps) => {
  const { message, modal } = App.useApp();
  const queryClient = useQueryClient();
  const historyQuery = useQuery({
    queryKey: [
      "replacement-history",
      { projectId, scriptId, episodeId },
    ],
    queryFn: () =>
      getReplacementHistory(projectId, {
        script_id: scriptId ?? undefined,
        episode_id: episodeId ?? undefined,
        page: 1,
        page_size: 50,
      }),
    enabled: open,
  });
  const invalidateRestoredState = () => {
    queryClient.removeQueries({ queryKey: ["shots"] });
    queryClient.removeQueries({ queryKey: ["shot"] });
    void queryClient.invalidateQueries({ queryKey: ["replacement-history"] });
    void queryClient.invalidateQueries({ queryKey: ["episodes"] });
    void queryClient.invalidateQueries({ queryKey: ["episode"] });
    void queryClient.invalidateQueries({ queryKey: ["episode-versions"] });
    void queryClient.invalidateQueries({ queryKey: ["projects"] });
    void queryClient.invalidateQueries({ queryKey: ["project"] });
    void queryClient.invalidateQueries({ queryKey: ["assets"] });
    void queryClient.invalidateQueries({ queryKey: ["videos"] });
    void queryClient.invalidateQueries({ queryKey: ["costs"] });
    void queryClient.invalidateQueries({ queryKey: ["jobs"] });
  };
  const restoreMutation = useMutation({
    mutationFn: (batchId: string) => restoreReplacementHistory(batchId),
    onSuccess: (result) => {
      message.success(result.message);
      invalidateRestoredState();
      onRestored?.();
    },
    onError: (error) => {
      if (
        isApiError(error) &&
        error.code === "REPLACEMENT_VERSION_CONFLICT"
      ) {
        message.warning("请先恢复原剧集版本！");
        return;
      }
      if (isApiError(error) && error.code === "REPLACEMENT_JOB_ACTIVE") {
        message.warning(
          "当前有正在进行中的任务，请等待任务完成后执行恢复操作",
        );
        return;
      }
      message.error(getErrorMessage(error));
    },
  });
  const deleteMutation = useMutation({
    mutationFn: (batchId: string) => deleteReplacementHistory(batchId),
    onSuccess: (result) => {
      message.success(result.message);
      void queryClient.invalidateQueries({ queryKey: ["replacement-history"] });
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });

  const requestRestore = (item: ReplacementHistoryItem) => {
    modal.confirm({
      title: "恢复这个历史版本？",
      content:
        "恢复后，历史版本会重新成为当前结果，当前结果会自动归档为新的历史版本，可再次切回。",
      okText: "恢复并切换",
      cancelText: "取消",
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await restoreMutation.mutateAsync(item.batch_id);
        } catch {
          // The mutation-level handler shows the actionable toast.
        }
      },
    });
  };

  const requestDelete = (item: ReplacementHistoryItem) => {
    modal.confirm({
      title: "永久删除这个历史版本？",
      content:
        item.dependent_count > 0
          ? `该历史版本下有 ${item.dependent_count} 个依赖分镜版本。确认后会连同这些版本一起永久删除，当前版本不受影响。删除后无法恢复。`
          : "只会删除已经归档的旧版本。当前版本、项目进度和剧集进度不会变化。删除后无法恢复。",
      okText: "永久删除",
      cancelText: "取消",
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await deleteMutation.mutateAsync(item.batch_id);
        } catch {
          // The mutation-level handler shows the error message.
        }
      },
    });
  };

  const renderHistoryItem = (
    item: ReplacementHistoryItem,
    nested = false,
  ) => {
    const restoreBlockedReason = activeJobsLoading
      ? "正在检查当前项目任务状态，请稍候"
      : hasActiveJobs
        ? "当前有正在进行中的任务，请等待任务完成后执行恢复操作"
        : !item.restorable
          ? (item.blocked_reason ?? "当前历史版本不可恢复")
          : null;
    return (
      <List.Item
        key={item.batch_id}
        className={
          nested
            ? "replacement-history-item replacement-history-child"
            : "replacement-history-item"
        }
        actions={[
          <Tooltip
            key="restore"
            title={restoreBlockedReason}
            classNames={{ root: "replacement-restore-tooltip" }}
          >
            <span className="replacement-restore-action">
              <Button
                type="link"
                icon={<RollbackOutlined />}
                disabled={Boolean(restoreBlockedReason)}
                loading={
                  restoreMutation.isPending &&
                  restoreMutation.variables === item.batch_id
                }
                onClick={() => requestRestore(item)}
              >
                恢复
              </Button>
            </span>
          </Tooltip>,
          <Button
            key="delete"
            danger
            type="link"
            icon={<DeleteOutlined />}
            loading={
              deleteMutation.isPending &&
              deleteMutation.variables === item.batch_id
            }
            onClick={() => requestDelete(item)}
          >
            删除
          </Button>,
        ]}
      >
        <List.Item.Meta
          avatar={<HistoryOutlined />}
          title={
            <Space wrap>
              <strong>{item.root_name}</strong>
              <Tag color="blue">{KIND_LABELS[item.kind]}</Tag>
              <Tag>{formatRemaining(item.remaining_seconds)}</Tag>
            </Space>
          }
          description={
            <div className="drawer-stack">
              <span className="replacement-history-counts">
                {formatCounts(item.item_counts)}
              </span>
              <span className="muted-text">
                创建 {formatDateTime(item.created_at)} · 保留至{" "}
                {formatDateTime(item.purge_after)}
              </span>
              {item.blocked_reason && (
                <span className="muted-text">{item.blocked_reason}</span>
              )}
              {item.source_job_id && <code>任务 {item.source_job_id}</code>}
            </div>
          }
        />
      </List.Item>
    );
  };
  const historyGroups = groupReplacementHistory(historyQuery.data?.items);

  return (
    <Drawer
      title="历史版本"
      width="min(660px, 100vw)"
      open={open}
      onClose={onClose}
      destroyOnHidden
    >
      <div className="drawer-stack">
        <Alert
          type="info"
          showIcon
          className="replacement-history-notice"
          message="系统替换记录独立保留 7 天，不计入回收站。"
        />
        {historyQuery.isLoading && <Skeleton active paragraph={{ rows: 5 }} />}
        {historyQuery.error && (
          <Alert
            type="error"
            showIcon
            message="历史版本加载失败"
            description={getErrorMessage(historyQuery.error)}
          />
        )}
        {!historyQuery.isLoading && !historyQuery.error && (
          <>
            {historyGroups.length === 0 && (
              <div className="replacement-history-empty">暂无被替换的历史版本</div>
            )}
            {historyGroups.map((group) => (
              <section className="replacement-history-group" key={group.key}>
                {group.parent.kind === "RESET_EPISODES" ? (
                  <div className="replacement-history-group-title">
                    <Space wrap>
                      <span>剧集版本组</span>
                      <Tag>{group.children.length} 个关联分镜版本</Tag>
                    </Space>
                  </div>
                ) : null}
                <List split={false}>{renderHistoryItem(group.parent)}</List>
                {group.children.length > 0 && (
                  <div className="replacement-history-children">
                    <div className="replacement-history-child-label">
                      基于该剧集版本的旧分镜
                    </div>
                    <List split={false}>
                      {group.children.map((child) =>
                        renderHistoryItem(child, true),
                      )}
                    </List>
                  </div>
                )}
              </section>
            ))}
          </>
        )}
      </div>
    </Drawer>
  );
};

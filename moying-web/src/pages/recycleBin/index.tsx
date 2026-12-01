import {
  DeleteOutlined,
  FileTextOutlined,
  PictureOutlined,
  ProjectOutlined,
  RollbackOutlined,
  VideoCameraOutlined,
} from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  Descriptions,
  Drawer,
  Image,
  Input,
  Pagination,
  Select,
  Skeleton,
  Space,
  Table,
  Tag,
  Tooltip,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import { getProjects } from "@/api/project";
import {
  batchPermanentlyDeleteRecycleBin,
  batchRestoreResources,
  getRecycleBin,
  getRecycleBinDetail,
  permanentlyDeleteRecycleBinItem,
} from "@/api/recycleBin";
import { AsyncState, PageHeader } from "@/components/common";
import type { ResourceType } from "@/interface/common";
import type {
  BatchRestoreResult,
  RecycleBinDetail,
  RecycleBinItem,
  RecycleBinStatus,
} from "@/interface/recycleBin";
import { formatDateTime } from "@/utils/format";
import "@/pages/recycleBin/recycleBin.css";

const RESOURCE_LABELS: Record<string, string> = {
  PROJECT: "项目",
  SCRIPT: "剧本",
  EPISODE: "剧集",
  SHOT: "分镜",
  ASSET: "资产",
  VIDEO_GENERATION_BATCH: "视频批次",
  VIDEO_SEGMENT: "视频片段",
  EPISODE_VIDEO: "整集视频",
  NOVEL: "小说",
};

const COUNT_LABELS: Record<string, string> = {
  project: "项目",
  script: "剧本",
  episode: "剧集",
  shot: "镜头",
  asset: "资产",
  video_generation_batch: "视频批次",
  video_segment: "视频",
  episode_video: "整集视频",
  novel: "小说",
};

const STATUS_LABELS: Record<RecycleBinStatus, string> = {
  RECOVERABLE: "可恢复",
  EXPIRING: "即将到期",
  EXPIRED: "已过期",
};

const RESOURCE_OPTIONS = [
  { value: "PROJECT", label: "项目" },
  { value: "SCRIPT", label: "剧本" },
  { value: "EPISODE", label: "剧集" },
  { value: "SHOT", label: "分镜" },
  { value: "ASSET", label: "资产" },
  { value: "VIDEO_GENERATION_BATCH", label: "视频批次" },
  { value: "VIDEO_SEGMENT", label: "视频片段" },
  { value: "EPISODE_VIDEO", label: "整集视频" },
];

const formatRemaining = (item: RecycleBinItem): string => {
  if (item.status === "EXPIRED") return "已过期";
  if (item.remaining_seconds === null) return "按默认策略";
  const totalMinutes = Math.max(0, Math.ceil(item.remaining_seconds / 60));
  const days = Math.floor(totalMinutes / (24 * 60));
  const hours = Math.floor((totalMinutes % (24 * 60)) / 60);
  const minutes = totalMinutes % 60;
  if (days > 0) return `${days} 天 ${hours} 小时`;
  if (hours > 0) return `${hours} 小时 ${minutes} 分钟`;
  return `${minutes} 分钟`;
};

const formatCounts = (counts: Record<string, number>): string => {
  const parts = Object.entries(counts)
    .filter(([, count]) => count > 0)
    .map(([kind, count]) => `${COUNT_LABELS[kind] ?? kind} ${count}`);
  return parts.length ? parts.join(" · ") : "1 项";
};

const resourceIcon = (type: ResourceType) => {
  if (type === "PROJECT" || type === "SCRIPT") return <ProjectOutlined />;
  if (type === "ASSET" || type === "SHOT" || type === "EPISODE") {
    return <PictureOutlined />;
  }
  if (type.startsWith("VIDEO") || type === "EPISODE_VIDEO") {
    return <VideoCameraOutlined />;
  }
  return <FileTextOutlined />;
};

const statusTag = (status: RecycleBinStatus) => {
  const color =
    status === "RECOVERABLE" ? "green" : status === "EXPIRING" ? "orange" : "red";
  return <Tag color={color}>{STATUS_LABELS[status]}</Tag>;
};

const RecycleBinPage = () => {
  const { message, modal } = App.useApp();
  const queryClient = useQueryClient();
  const [resourceType, setResourceType] = useState<ResourceType | undefined>();
  const [projectId, setProjectId] = useState<string | undefined>();
  const [status, setStatus] = useState<RecycleBinStatus | undefined>();
  const [keyword, setKeyword] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [activeBatchId, setActiveBatchId] = useState<string | null>(null);

  const projectsQuery = useQuery({
    queryKey: ["projects", { page: 1, page_size: 100 }],
    queryFn: () => getProjects({ page: 1, page_size: 100 }),
  });
  const recycleQuery = useQuery({
    queryKey: [
      "recycle-bin",
      { resourceType, projectId, status, keyword, page, pageSize },
    ],
    queryFn: () =>
      getRecycleBin({
        resource_type: resourceType,
        project_id: projectId,
        status,
        keyword: keyword || undefined,
        page,
        page_size: pageSize,
      }),
  });
  const detailQuery = useQuery({
    queryKey: ["recycle-bin", activeBatchId],
    queryFn: () => getRecycleBinDetail(activeBatchId as string),
    enabled: Boolean(activeBatchId),
  });

  const showRestoreResult = (result: BatchRestoreResult) => {
    const { summary } = result;
    if (summary.rejected_count > 0) {
      const firstFailure = result.items.find((item) => item.status === "REJECTED");
      message.warning(
        `恢复完成：成功 ${summary.restored_count}，失败 ${summary.rejected_count}${
          firstFailure ? `；${firstFailure.message}` : ""
        }`,
      );
      return;
    }
    message.success(`已恢复 ${summary.restored_count} 项资源`);
  };

  const restoreMutation = useMutation({
    mutationFn: (item: RecycleBinItem) =>
      batchRestoreResources({
        items: [
          {
            resource_type: item.root_resource_type,
            resource_id: item.root_resource_id,
          },
        ],
      }),
    onSuccess: (result) => {
      showRestoreResult(result);
      setSelectedIds([]);
      void queryClient.invalidateQueries({ queryKey: ["recycle-bin"] });
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      void queryClient.invalidateQueries({ queryKey: ["assets"] });
      void queryClient.invalidateQueries({ queryKey: ["videos"] });
    },
  });
  const batchRestoreMutation = useMutation({
    mutationFn: (items: RecycleBinItem[]) =>
      batchRestoreResources({
        items: items.map((item) => ({
          resource_type: item.root_resource_type,
          resource_id: item.root_resource_id,
        })),
      }),
    onSuccess: (result) => {
      showRestoreResult(result);
      setSelectedIds([]);
      void queryClient.invalidateQueries({ queryKey: ["recycle-bin"] });
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      void queryClient.invalidateQueries({ queryKey: ["assets"] });
      void queryClient.invalidateQueries({ queryKey: ["videos"] });
    },
  });

  const items = recycleQuery.data?.items ?? [];
  const selectedItems = items.filter((item) => selectedIds.includes(item.batch_id));
  const selectedRestorableItems = selectedItems.filter((item) => item.restorable);

  const invalidateAfterPermanentDelete = () => {
    setSelectedIds([]);
    void queryClient.invalidateQueries({ queryKey: ["recycle-bin"] });
    void queryClient.invalidateQueries({ queryKey: ["projects"] });
    void queryClient.invalidateQueries({ queryKey: ["assets"] });
    void queryClient.invalidateQueries({ queryKey: ["videos"] });
    void queryClient.invalidateQueries({ queryKey: ["costs"] });
    void queryClient.invalidateQueries({ queryKey: ["jobs"] });
  };

  const permanentDeleteMutation = useMutation({
    mutationFn: (item: RecycleBinItem) => permanentlyDeleteRecycleBinItem(item.batch_id),
    onSuccess: (result) => {
      if (result.status === "REJECTED") {
        message.error(result.message);
        return;
      }
      message.success("已永久删除，数据无法恢复");
      if (activeBatchId === result.batch_id) setActiveBatchId(null);
      invalidateAfterPermanentDelete();
    },
    onError: (error) => {
      message.error(error instanceof Error ? error.message : "永久删除失败");
    },
  });

  const batchPermanentDeleteMutation = useMutation({
    mutationFn: (targets: RecycleBinItem[]) =>
      batchPermanentlyDeleteRecycleBin({
        batch_ids: targets.map((item) => item.batch_id),
      }),
    onSuccess: (result) => {
      if (result.summary.rejected_count > 0) {
        const firstFailure = result.items.find((item) => item.status === "REJECTED");
        message.warning(
          `永久删除完成：成功 ${result.summary.deleted_count}，失败 ${result.summary.rejected_count}${
            firstFailure ? `；${firstFailure.message}` : ""
          }`,
        );
      } else {
        message.success(`已永久删除 ${result.summary.deleted_count} 项，数据无法恢复`);
      }
      if (activeBatchId && result.items.some((item) => item.batch_id === activeBatchId)) {
        setActiveBatchId(null);
      }
      invalidateAfterPermanentDelete();
    },
    onError: (error) => {
      message.error(error instanceof Error ? error.message : "批量永久删除失败");
    },
  });

  const confirmPermanentDelete = (targets: RecycleBinItem[]) => {
    if (targets.length === 0) return;
    const single = targets.length === 1;
    modal.confirm({
      title: single ? `永久删除「${targets[0].root_name}」？` : `永久删除选中的 ${targets.length} 项？`,
      content: (
        <div className="drawer-stack">
          <Alert
            type="error"
            showIcon
            message="删除后不可恢复"
            description="数据库记录、关联资源和已无引用的媒体文件将被永久清理。"
          />
        </div>
      ),
      okText: "永久删除",
      okButtonProps: { danger: true },
      cancelText: "取消",
      onOk: () =>
        single
          ? permanentDeleteMutation.mutateAsync(targets[0])
          : batchPermanentDeleteMutation.mutateAsync(targets),
    });
  };

  const columns: ColumnsType<RecycleBinItem> = [
    {
      title: "资源",
      key: "resource",
      width: 270,
      render: (_, item) => (
        <div className="recycle-resource">
          <div className="recycle-resource-preview">
            {item.thumbnail_url ? (
              <Image
                src={item.thumbnail_url}
                alt=""
                width={46}
                height={46}
                preview={false}
              />
            ) : (
              <span>{resourceIcon(item.root_resource_type)}</span>
            )}
          </div>
          <div className="recycle-resource-copy">
            <strong>{item.root_name}</strong>
            <span>
              {RESOURCE_LABELS[item.root_resource_type] ?? item.root_resource_type}
            </span>
          </div>
        </div>
      ),
    },
    {
      title: "所属项目",
      dataIndex: "project_name",
      width: 150,
      render: (value: string | null) => value ?? "--",
    },
    {
      title: "删除范围",
      key: "counts",
      width: 250,
      render: (_, item) => (
        <span className="recycle-counts">{formatCounts(item.item_counts)}</span>
      ),
    },
    {
      title: "删除时间",
      dataIndex: "deleted_at",
      width: 135,
      render: (value: string) => formatDateTime(value),
    },
    {
      title: "剩余保留",
      key: "remaining",
      width: 150,
      render: (_, item) => (
        <div className="recycle-expiry">
          {statusTag(item.status)}
          <span>{formatRemaining(item)}</span>
        </div>
      ),
    },
    {
      title: "操作",
      key: "actions",
      width: 205,
      render: (_, item) => (
        <Space size={2} onClick={(event) => event.stopPropagation()}>
          {item.restorable ? (
            <Button
              type="link"
              size="small"
              icon={<RollbackOutlined />}
              loading={
                restoreMutation.isPending &&
                restoreMutation.variables?.batch_id === item.batch_id
              }
              onClick={() => restoreMutation.mutate(item)}
            >
              恢复
            </Button>
          ) : (
            <Tooltip title={item.blocked_reason}>
              <Button type="link" size="small" disabled>
                无法恢复
              </Button>
            </Tooltip>
          )}
          <Button
            danger
            type="link"
            size="small"
            icon={<DeleteOutlined />}
            loading={
              permanentDeleteMutation.isPending &&
              permanentDeleteMutation.variables?.batch_id === item.batch_id
            }
            onClick={() => confirmPermanentDelete([item])}
          >
            删除
          </Button>
          <Button type="link" size="small" onClick={() => setActiveBatchId(item.batch_id)}>
            详情
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <div className="page-wrap">
      <PageHeader
        title="回收站"
        description="已删除资源默认保留 7 天，可在到期前恢复；也可立即永久删除。"
        extra={
          <Space>
            <Button
              type="primary"
              icon={<RollbackOutlined />}
              disabled={selectedRestorableItems.length === 0}
              loading={batchRestoreMutation.isPending}
              onClick={() => batchRestoreMutation.mutate(selectedRestorableItems)}
            >
              批量恢复
            </Button>
            <Button
              danger
              icon={<DeleteOutlined />}
              disabled={selectedItems.length === 0}
              loading={batchPermanentDeleteMutation.isPending}
              onClick={() => confirmPermanentDelete(selectedItems)}
            >
              批量删除
            </Button>
          </Space>
        }
      />
      <Alert
        type="warning"
        showIcon
        className="recycle-notice"
        message="恢复只作用于本次删除范围；永久删除会清理数据库记录和存储文件，且不可撤销。"
      />
      <div className="filter-bar recycle-filter-bar">
        <Select
          allowClear
          value={resourceType}
          placeholder="全部资源"
          style={{ width: 145 }}
          options={RESOURCE_OPTIONS}
          onChange={(value) => {
            setResourceType(value as ResourceType | undefined);
            setPage(1);
            setSelectedIds([]);
          }}
        />
        <Select
          allowClear
          value={projectId}
          placeholder="全部项目"
          style={{ width: 190 }}
          options={projectsQuery.data?.items.map((project) => ({
            value: project.id,
            label: project.name,
          }))}
          onChange={(value) => {
            setProjectId(value);
            setPage(1);
            setSelectedIds([]);
          }}
        />
        <Select
          allowClear
          value={status}
          placeholder="全部状态"
          style={{ width: 130 }}
          options={[
            { value: "RECOVERABLE", label: "可恢复" },
            { value: "EXPIRING", label: "即将到期" },
            { value: "EXPIRED", label: "已过期" },
          ]}
          onChange={(value) => {
            setStatus(value as RecycleBinStatus | undefined);
            setPage(1);
            setSelectedIds([]);
          }}
        />
        <Input.Search
          allowClear
          placeholder="搜索名称或项目"
          style={{ width: 230 }}
          onSearch={(value) => {
            setKeyword(value.trim());
            setPage(1);
            setSelectedIds([]);
          }}
        />
        <span className="muted-text">已选择 {selectedIds.length} 项</span>
      </div>
      <AsyncState
        loading={recycleQuery.isLoading}
        error={recycleQuery.error}
        empty={items.length === 0}
        emptyText="回收站中暂无已删除资源"
        onRetry={() => void recycleQuery.refetch()}
      >
        <Table
          rowKey="batch_id"
          columns={columns}
          dataSource={items}
          pagination={false}
          scroll={{ x: 1210 }}
          rowClassName="clickable-row"
          onRow={(item) => ({ onClick: () => setActiveBatchId(item.batch_id) })}
          rowSelection={{
            selectedRowKeys: selectedIds,
            onChange: (keys) => setSelectedIds(keys.map(String)),
          }}
        />
      </AsyncState>
      {(recycleQuery.data?.total ?? 0) > 0 && (
        <Pagination
          className="library-pagination job-pagination"
          size="small"
          current={page}
          pageSize={pageSize}
          pageSizeOptions={["10", "20", "50"]}
          total={recycleQuery.data?.total ?? 0}
          showSizeChanger
          showTotal={(total) => `共 ${total} 条删除记录`}
          onChange={(nextPage, nextPageSize) => {
            const sizeChanged = nextPageSize !== pageSize;
            setPageSize(nextPageSize);
            setPage(sizeChanged ? 1 : nextPage);
            setSelectedIds([]);
          }}
        />
      )}
      <RecycleBinDrawer
        detail={detailQuery.data}
        loading={detailQuery.isLoading}
        error={detailQuery.error}
        open={Boolean(activeBatchId)}
        onClose={() => setActiveBatchId(null)}
        onRestore={(item) => restoreMutation.mutate(item)}
        restoring={
          restoreMutation.isPending &&
          restoreMutation.variables?.batch_id === detailQuery.data?.batch_id
        }
        onPermanentDelete={confirmPermanentDelete}
        deleting={
          permanentDeleteMutation.isPending &&
          permanentDeleteMutation.variables?.batch_id === detailQuery.data?.batch_id
        }
      />
    </div>
  );
};

interface RecycleBinDrawerProps {
  detail: RecycleBinDetail | undefined;
  loading: boolean;
  error: unknown;
  open: boolean;
  onClose: () => void;
  onRestore: (item: RecycleBinDetail) => void;
  restoring: boolean;
  onPermanentDelete: (targets: RecycleBinDetail[]) => void;
  deleting: boolean;
}

const RecycleBinDrawer = ({
  detail,
  loading,
  error,
  open,
  onClose,
  onRestore,
  restoring,
  onPermanentDelete,
  deleting,
}: RecycleBinDrawerProps) => (
  <Drawer
    title="回收站详情"
    width={620}
    open={open}
    onClose={onClose}
    destroyOnHidden
  >
    {loading && <Skeleton active paragraph={{ rows: 8 }} />}
    {Boolean(error) && (
      <Alert type="error" showIcon message="回收站详情加载失败" />
    )}
    {detail && (
      <div className="drawer-stack">
        <div className="recycle-detail-heading">
          <div>
            <span>{RESOURCE_LABELS[detail.root_resource_type] ?? detail.root_resource_type}</span>
            <h3>{detail.root_name}</h3>
          </div>
          {statusTag(detail.status)}
        </div>
        {detail.blocked_reason && (
          <Alert type="warning" showIcon message={detail.blocked_reason} />
        )}
        <Descriptions column={2} size="small" bordered>
          <Descriptions.Item label="所属项目">
            {detail.project_name ?? "--"}
          </Descriptions.Item>
          <Descriptions.Item label="剩余保留">
            {formatRemaining(detail)}
          </Descriptions.Item>
          <Descriptions.Item label="删除时间">
            {formatDateTime(detail.deleted_at)}
          </Descriptions.Item>
          <Descriptions.Item label="计划清理时间">
            {formatDateTime(detail.purge_after)}
          </Descriptions.Item>
          <Descriptions.Item label="删除范围" span={2}>
            {formatCounts(detail.item_counts)}
          </Descriptions.Item>
        </Descriptions>
        <div>
          <h4 className="section-label">级联资源</h4>
          <Table
            rowKey={(item) => `${item.resource_type}:${item.resource_id}`}
            size="small"
            pagination={false}
            dataSource={detail.items}
            columns={[
              {
                title: "类型",
                dataIndex: "resource_type",
                render: (value: string) => RESOURCE_LABELS[value] ?? value,
              },
              {
                title: "资源 ID",
                dataIndex: "resource_id",
                render: (value: string) => <code>{value}</code>,
              },
              {
                title: "级联",
                dataIndex: "cascade",
                width: 70,
                render: (value: boolean) => (value ? "是" : "根资源"),
              },
            ]}
          />
        </div>
        <Space>
          <Button
            type="primary"
            icon={<RollbackOutlined />}
            disabled={!detail.restorable}
            loading={restoring}
            onClick={() => onRestore(detail)}
          >
            恢复此次删除
          </Button>
          <Button
            danger
            icon={<DeleteOutlined />}
            loading={deleting}
            onClick={() => onPermanentDelete([detail])}
          >
            永久删除
          </Button>
        </Space>
      </div>
    )}
  </Drawer>
);

export default RecycleBinPage;

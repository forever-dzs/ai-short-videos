import {
  ReloadOutlined,
  StopOutlined,
  UndoOutlined,
} from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  DatePicker,
  Pagination,
  Select,
  Space,
  Switch,
  Table,
  Tooltip,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import type { Dayjs } from "dayjs";
import { useState } from "react";
import {
  batchCancelJobs,
  batchRetryJobs,
  cancelJob,
  getJobs,
  getJobStats,
  retryJob,
} from "@/api/job";
import { AsyncState, JobStatusTag, PageHeader } from "@/components/common";
import { JobDrawer, JobProgress } from "@/components/job";
import type { Job } from "@/interface/job";
import type { JobStatus } from "@/interface/enums";
import {
  isWholeSelectionEligible,
  selectionContainsRetriedJobs,
} from "@/pages/job/batchSelection";
import { JobKpi } from "@/pages/job/components/JobKpi";
import { JobTypeTag } from "@/pages/job/components/JobTypeTag";
import { formatDateTime, formatDuration } from "@/utils/format";
import { getErrorMessage } from "@/utils/errorCode";
import "@/pages/job/job.css";

const ACTIVE_JOB_STATUSES: JobStatus[] = [
  "PENDING",
  "QUEUED",
  "RUNNING",
  "WAITING_PROVIDER",
  "WAITING_REVIEW",
];

const DEFAULT_PAGE_SIZE = 10;
const PAGE_SIZE_OPTIONS = ["10", "20", "50"];

const JobPage = () => {
  const { message } = App.useApp();
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<JobStatus | undefined>();
  const [failedOnly, setFailedOnly] = useState(false);
  const [includeResolvedFailures, setIncludeResolvedFailures] = useState(false);
  const [createdRange, setCreatedRange] = useState<[Dayjs, Dayjs] | null>(null);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);

  const jobsQuery = useQuery({
    queryKey: [
      "jobs",
      {
        status,
        failed_only: failedOnly,
        include_resolved_failures: includeResolvedFailures,
        created_from: createdRange?.[0].startOf("day").toISOString(),
        created_to: createdRange?.[1].endOf("day").toISOString(),
        page,
        page_size: pageSize,
      },
    ],
    queryFn: () =>
      getJobs({
        status,
        failed_only: failedOnly || undefined,
        include_resolved_failures: includeResolvedFailures || undefined,
        created_from: createdRange?.[0].startOf("day").toISOString(),
        created_to: createdRange?.[1].endOf("day").toISOString(),
        page,
        page_size: pageSize,
      }),
    refetchInterval: 8000,
  });
  const statsQuery = useQuery({
    queryKey: ["jobs", "stats"],
    queryFn: getJobStats,
    refetchInterval: 8000,
  });
  const refresh = async () => {
    setSelectedIds([]);
    setRefreshing(true);
    try {
      await queryClient.invalidateQueries({ queryKey: ["jobs"] });
    } finally {
      setRefreshing(false);
    }
  };
  const cancelMutation = useMutation({
    mutationFn: (id: string) => cancelJob(id),
    onSuccess: () => {
      message.success("取消请求已提交，等待服务端进入终态");
      void refresh();
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });
  const batchCancelMutation = useMutation({
    mutationFn: () => batchCancelJobs({ job_ids: selectedIds }),
    onSuccess: (result) => {
      showBatchResult(result.items, "批量取消");
      void refresh();
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });
  const retryMutation = useMutation({
    mutationFn: (id: string) => retryJob(id),
    onSuccess: (job) => {
      message.success(`已创建重试任务 ${job.job_id}`);
      void refresh();
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });
  const batchRetryMutation = useMutation({
    mutationFn: () => batchRetryJobs({ job_ids: selectedIds }),
    onSuccess: (result) => {
      showBatchResult(result.items, "批量重试");
      void refresh();
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });
  const jobs = jobsQuery.data?.items ?? [];
  const showResolvedFailureToggle = failedOnly || status === "FAILED";
  const selectedJobs = jobs.filter((job) => selectedIds.includes(job.id));
  const allBatchCancelEligible = isWholeSelectionEligible(
    selectedIds,
    selectedJobs,
    (job) => ACTIVE_JOB_STATUSES.includes(job.status),
  );
  const allBatchRetryEligible = isWholeSelectionEligible(
    selectedIds,
    selectedJobs,
    (job) => job.retryable,
  );
  const hasSelectedJobs = selectedIds.length > 0;

  const showBatchResult = (
    items: Array<{ success: boolean; message: string }>,
    action: string,
  ) => {
    const failed = items.filter((item) => !item.success);
    if (failed.length) {
      message.warning(
        `${action}完成：成功 ${items.length - failed.length}，失败 ${failed.length}；${failed[0].message}`,
      );
    } else {
      message.success(`${action}完成：${items.length} 项`);
    }
  };

  const handleBatchCancel = () => {
    if (!allBatchCancelEligible) {
      message.warning("当前勾选任务含有不可取消数据，请调整后取消");
      return;
    }
    batchCancelMutation.mutate();
  };

  const handleBatchRetry = () => {
    if (!allBatchRetryEligible) {
      message.warning(
        selectionContainsRetriedJobs(selectedJobs)
          ? "当前勾选任务位于同一重试链，请只选择最新失败任务"
          : "当前勾选任务含有不可重试数据，请调整后重试",
      );
      return;
    }
    batchRetryMutation.mutate();
  };

  const columns: ColumnsType<Job> = [
    {
      title: "任务",
      dataIndex: "job_type",
      width: 220,
      render: (value: string, job) => (
        <div className="job-name-cell">
          <JobTypeTag type={value} />
          <strong>{job.stage ?? "待执行"}</strong>
          <span>{job.id}</span>
          {(job.parent_job_id ||
            job.has_retry_child ||
            job.retry_resolved_by_job_id) && (
            <div className="job-retry-badges">
              {job.parent_job_id && <span>重试任务</span>}
              {job.has_retry_child && <span>已重试</span>}
              {job.retry_resolved_by_job_id && (
                <span className="is-resolved">已解决</span>
              )}
            </div>
          )}
        </div>
      ),
    },
    {
      title: "状态",
      dataIndex: "status",
      width: 130,
      render: (value: JobStatus, job) => (
        <div className="job-status-cell">
          <JobStatusTag status={value} />
          {job.retry_resolved_by_job_id && (
            <span className="job-resolved-badge">已解决</span>
          )}
        </div>
      ),
    },
    {
      title: "进度与阶段",
      key: "progress",
      width: 260,
      render: (_, job) => (
        <div className="table-progress">
          <JobProgress job={job} />
          {job.error_code && (
            <span className="error-code">{job.error_code}</span>
          )}
        </div>
      ),
    },
    {
      title: "提交时间",
      dataIndex: "created_at",
      width: 110,
      render: (value: string) => formatDateTime(value),
    },
    {
      title: "耗时",
      key: "duration",
      width: 90,
      render: (_, job) =>
        job.started_at
          ? formatDuration(
              Math.max(
                0,
                (new Date(job.finished_at ?? Date.now()).getTime() -
                  new Date(job.started_at).getTime()) /
                  1000,
              ),
            )
          : "--",
    },
    {
      title: "操作",
      key: "actions",
      width: 146,
      render: (_, job) => (
        <Space
          size={4}
          className="job-table-actions"
          onClick={(event) => event.stopPropagation()}
        >
          {ACTIVE_JOB_STATUSES.includes(job.status) && (
            <Button
              type="link"
              size="small"
              className="job-action-cancel"
              loading={
                cancelMutation.isPending &&
                cancelMutation.variables === job.id
              }
              onClick={() => cancelMutation.mutate(job.id)}
            >
              取消
            </Button>
          )}
          {job.retryable && (
            <Button
              type="link"
              size="small"
              className="job-action-retry"
              loading={
                retryMutation.isPending && retryMutation.variables === job.id
              }
              onClick={() => retryMutation.mutate(job.id)}
            >
              重试
            </Button>
          )}
          {job.status === "FAILED" &&
            job.has_retry_child &&
            (job.retry_resolved_by_job_id || job.retry_child_job_id) && (
              <Button
                type="link"
                size="small"
                className="job-action-follow"
                onClick={() =>
                  setActiveJobId(
                    job.retry_resolved_by_job_id ??
                      (job.retry_child_job_id as string),
                  )
                }
              >
                {job.retry_resolved_by_job_id
                  ? "查看解决任务"
                  : "查看后续"}
              </Button>
            )}
          {job.status === "FAILED" &&
            !job.retryable &&
            !job.has_retry_child && (
              <Tooltip title="该错误类型不支持直接重试">
                <Button type="link" size="small" disabled>
                  不可重试
                </Button>
              </Tooltip>
            )}
          <Button
            size="small"
            type="link"
            className="job-action-detail"
            onClick={() => setActiveJobId(job.id)}
          >
            详情
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <div className="page-wrap">
      <PageHeader
        title="任务中心"
        description="任务状态、取消与重试均以服务端为准；SSE 断线时自动切换 REST 轮询。"
        extra={
          <Space>
            <Button
              icon={<ReloadOutlined />}
              loading={refreshing}
              onClick={() => void refresh()}
            >
              刷新
            </Button>
            <Button
              icon={<StopOutlined />}
              disabled={!hasSelectedJobs}
              loading={batchCancelMutation.isPending}
              onClick={handleBatchCancel}
            >
              批量取消
            </Button>
            <Button
              type="primary"
              icon={<UndoOutlined />}
              disabled={!hasSelectedJobs}
              loading={batchRetryMutation.isPending}
              onClick={handleBatchRetry}
            >
              批量重试
            </Button>
          </Space>
        }
      />
      <JobKpi
        stats={statsQuery.data}
        loading={statsQuery.isLoading}
        error={statsQuery.error}
      />
      <div className="filter-bar">
        <Select
          allowClear
          value={status}
          placeholder="全部状态"
          style={{ width: 150 }}
          options={[
            { value: "RUNNING", label: "运行中" },
            { value: "QUEUED", label: "排队中" },
            { value: "PENDING", label: "待执行" },
            { value: "WAITING_PROVIDER", label: "等待供应商" },
            { value: "WAITING_REVIEW", label: "等待审核" },
            { value: "CANCELLING", label: "取消中" },
            { value: "FAILED", label: "失败" },
            { value: "SUCCEEDED", label: "成功" },
            { value: "CANCELLED", label: "已取消" },
          ]}
          onChange={(value) => {
            setStatus(value as JobStatus | undefined);
            setIncludeResolvedFailures(false);
            setPage(1);
            setSelectedIds([]);
          }}
        />
        <Switch
          checked={failedOnly}
          checkedChildren="仅失败"
          unCheckedChildren="全部结果"
          onChange={(value) => {
            setFailedOnly(value);
            setIncludeResolvedFailures(false);
            setPage(1);
            setSelectedIds([]);
          }}
        />
        {showResolvedFailureToggle && (
          <Switch
            checked={includeResolvedFailures}
            checkedChildren="含已解决"
            unCheckedChildren="待处理失败"
            onChange={(value) => {
              setIncludeResolvedFailures(value);
              setPage(1);
              setSelectedIds([]);
            }}
          />
        )}
        <DatePicker.RangePicker
          value={createdRange}
          onChange={(value) => {
            setCreatedRange(value as [Dayjs, Dayjs] | null);
            setPage(1);
            setSelectedIds([]);
          }}
        />
        <span className="muted-text">
          已选择 {selectedIds.length} 个任务
        </span>
        <div className="toolbar-spacer" />
        {jobs.some((job) => job.error_code === "PROVIDER_TIMEOUT_UNKNOWN") && (
          <Tooltip title="结果待确认的任务禁止直接重试">
            <Alert
              type="warning"
              showIcon
              message="存在供应商结果待确认任务"
              className="inline-job-alert"
            />
          </Tooltip>
        )}
      </div>
      <AsyncState
        loading={jobsQuery.isLoading}
        error={jobsQuery.error}
        empty={jobs.length === 0}
        emptyText="当前筛选下没有任务"
        onRetry={() => void jobsQuery.refetch()}
      >
        <Table
          rowKey="id"
          columns={columns}
          dataSource={jobs}
          pagination={false}
          scroll={{ x: 1120 }}
          rowSelection={{
            selectedRowKeys: selectedIds,
            onChange: (keys) => setSelectedIds(keys.map(String)),
          }}
          rowClassName="clickable-row"
          onRow={(job) => ({ onClick: () => setActiveJobId(job.id) })}
        />
      </AsyncState>
      {(jobsQuery.data?.total ?? 0) > 0 && (
        <Pagination
          aria-label="任务列表分页"
          className="library-pagination job-pagination"
          size="small"
          current={page}
          pageSize={pageSize}
          pageSizeOptions={PAGE_SIZE_OPTIONS}
          total={jobsQuery.data?.total ?? 0}
          showSizeChanger
          showTotal={(total) => `共 ${total} 个任务`}
          onChange={(nextPage, nextPageSize) => {
            const pageSizeChanged = nextPageSize !== pageSize;
            setPageSize(nextPageSize);
            setPage(pageSizeChanged ? 1 : nextPage);
            setSelectedIds([]);
          }}
        />
      )}
      <JobDrawer
        jobId={activeJobId}
        open={Boolean(activeJobId)}
        onClose={() => setActiveJobId(null)}
        onOpenJob={setActiveJobId}
      />
    </div>
  );
};

export default JobPage;

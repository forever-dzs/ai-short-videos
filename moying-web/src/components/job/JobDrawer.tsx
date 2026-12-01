import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Descriptions,
  Drawer,
  Empty,
  Skeleton,
  Space,
  Table,
  Tag,
} from "antd";
import { cancelJob, getJob, getJobAttempts, retryJob } from "@/api/job";
import { JobProgress } from "@/components/job/JobProgress";
import { JobStatusTag } from "@/components/common/StatusTag";
import { formatDateTime } from "@/utils/format";
import { getErrorMessage } from "@/utils/errorCode";

interface JobDrawerProps {
  jobId: string | null;
  open: boolean;
  onClose: () => void;
  onOpenJob: (jobId: string) => void;
}

export const JobDrawer = ({
  jobId,
  open,
  onClose,
  onOpenJob,
}: JobDrawerProps) => {
  const queryClient = useQueryClient();
  const jobQuery = useQuery({
    queryKey: ["job", jobId],
    queryFn: () => getJob(jobId as string),
    enabled: open && Boolean(jobId),
    refetchOnWindowFocus: false,
    refetchInterval: false,
  });
  const attemptsQuery = useQuery({
    queryKey: ["job", jobId, "attempts"],
    queryFn: () => getJobAttempts(jobId as string),
    enabled: open && Boolean(jobId),
  });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["jobs"] });
    void queryClient.invalidateQueries({ queryKey: ["job", jobId] });
  };

  const cancelMutation = useMutation({
    mutationFn: () => cancelJob(jobId as string),
    onSuccess: refresh,
  });
  const retryMutation = useMutation({
    mutationFn: () => retryJob(jobId as string),
    onSuccess: () => {
      refresh();
    },
  });
  const job = jobQuery.data;
  const canCancel =
    job &&
    ["PENDING", "QUEUED", "RUNNING", "WAITING_PROVIDER", "WAITING_REVIEW"].includes(
      job.status,
    );

  return (
    <Drawer
      title="任务详情"
      width={620}
      open={open}
      onClose={onClose}
      destroyOnHidden
      extra={
        job && (
          <Space>
            {canCancel && (
              <Button
                onClick={() => cancelMutation.mutate()}
                loading={cancelMutation.isPending || job.status === "CANCELLING"}
              >
                请求取消
              </Button>
            )}
            {job.retryable && (
              <Button
                type="primary"
                loading={retryMutation.isPending}
                onClick={() => retryMutation.mutate()}
              >
                重试
              </Button>
            )}
            {job.status === "FAILED" &&
              job.has_retry_child &&
              (job.retry_resolved_by_job_id || job.retry_child_job_id) && (
                <Button
                  onClick={() =>
                    onOpenJob(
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
          </Space>
        )
      }
    >
      {jobQuery.isLoading && <Skeleton active paragraph={{ rows: 8 }} />}
      {jobQuery.error && (
        <Alert
          type="error"
          showIcon
          message="任务加载失败"
          description={getErrorMessage(jobQuery.error)}
        />
      )}
      {job && (
        <div className="drawer-stack">
          <div className="drawer-hero">
            <div>
              <div className="eyebrow">{job.job_type}</div>
              <h3>{job.stage ?? "等待执行"}</h3>
            </div>
            <Space size={6}>
              <JobStatusTag status={job.status} />
              {job.retry_resolved_by_job_id && <Tag color="green">已解决</Tag>}
            </Space>
          </div>
          <JobProgress job={job} />
          {job.error_code && (
            <Alert
              type={job.error_code === "PROVIDER_TIMEOUT_UNKNOWN" ? "warning" : "error"}
              showIcon
              message={job.error_code}
              description={job.error_message}
            />
          )}
          <Descriptions column={2} size="small" bordered>
            <Descriptions.Item label="任务 ID" span={2}>
              <code>{job.id}</code>
            </Descriptions.Item>
            <Descriptions.Item label="创建时间">
              {formatDateTime(job.created_at)}
            </Descriptions.Item>
            <Descriptions.Item label="完成时间">
              {formatDateTime(job.finished_at)}
            </Descriptions.Item>
            <Descriptions.Item label="尝试次数">
              {job.attempt_no} / {job.max_attempts}
            </Descriptions.Item>
            <Descriptions.Item label="父任务">
              {job.parent_job_id ? <code>{job.parent_job_id}</code> : "无"}
            </Descriptions.Item>
            <Descriptions.Item label="后续任务">
              {job.retry_resolved_by_job_id || job.retry_child_job_id ? (
                <Button
                  type="link"
                  size="small"
                  onClick={() =>
                    onOpenJob(
                      job.retry_resolved_by_job_id ??
                        (job.retry_child_job_id as string),
                    )
                  }
                >
                  {job.retry_resolved_by_job_id ?? job.retry_child_job_id}
                </Button>
              ) : (
                "无"
              )}
            </Descriptions.Item>
            <Descriptions.Item label="解决时间">
              {formatDateTime(job.retry_resolved_at ?? null)}
            </Descriptions.Item>
          </Descriptions>
          <div>
            <h4 className="section-label">输入参数快照</h4>
            <pre className="json-panel">
              {JSON.stringify(job.input_summary, null, 2)}
            </pre>
          </div>
          <div>
            <h4 className="section-label">输出摘要</h4>
            <pre className="json-panel">
              {JSON.stringify(job.output_payload ?? {}, null, 2)}
            </pre>
          </div>
          <div>
            <h4 className="section-label">执行尝试</h4>
            {attemptsQuery.isLoading ? (
              <Skeleton active paragraph={{ rows: 2 }} />
            ) : attemptsQuery.data?.items.length ? (
              <Table
                rowKey="id"
                size="small"
                pagination={false}
                dataSource={attemptsQuery.data.items}
                columns={[
                  { title: "次数", dataIndex: "attempt_no", width: 70 },
                  { title: "状态", dataIndex: "status", width: 110 },
                  { title: "Worker", dataIndex: "worker_id" },
                  {
                    title: "开始",
                    dataIndex: "started_at",
                    render: (value: string | null) => formatDateTime(value),
                  },
                  {
                    title: "结束",
                    dataIndex: "finished_at",
                    render: (value: string | null) => formatDateTime(value),
                  },
                ]}
              />
            ) : (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无执行记录" />
            )}
          </div>
        </div>
      )}
    </Drawer>
  );
};

import { Alert, Skeleton } from "antd";
import type { JobStats } from "@/interface/job";
import { getErrorMessage } from "@/utils/errorCode";

interface JobKpiProps {
  stats: JobStats | undefined;
  loading: boolean;
  error: unknown;
}

export const JobKpi = ({ stats, loading, error }: JobKpiProps) => {
  if (loading) {
    return <Skeleton active paragraph={{ rows: 2 }} className="kpi-skeleton" />;
  }
  if (error) {
    return (
      <Alert
        type="error"
        showIcon
        message="任务统计加载失败"
        description={getErrorMessage(error)}
      />
    );
  }
  return (
    <div className="kpi-grid">
      <div className="kpi-item">
        <span>全部任务</span>
        <strong>{stats?.total_count ?? "--"}</strong>
        <small>所有状态任务合计</small>
      </div>
      <div className="kpi-item">
        <span>运行中</span>
        <strong>{stats?.running_count ?? "--"}</strong>
        <small>实时事件更新 Query Cache</small>
      </div>
      <div className="kpi-item">
        <span>排队中</span>
        <strong>{stats?.queued_count ?? "--"}</strong>
        <small>QUEUED 状态</small>
      </div>
      <div className="kpi-item">
        <span>待执行</span>
        <strong>{stats?.pending_count ?? "--"}</strong>
        <small>PENDING 状态</small>
      </div>
      <div className="kpi-item">
        <span>等待供应商</span>
        <strong>{stats?.waiting_provider_count ?? "--"}</strong>
        <small>WAITING_PROVIDER</small>
      </div>
      <div className="kpi-item">
        <span>等待审核</span>
        <strong>{stats?.waiting_review_count ?? "--"}</strong>
        <small>WAITING_REVIEW</small>
      </div>
      <div className="kpi-item">
        <span>待处理失败</span>
        <strong className="text-error">{stats?.failed_today_count ?? "--"}</strong>
        <small>不含已由成功重试解决的历史失败</small>
      </div>
    </div>
  );
};

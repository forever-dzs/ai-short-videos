import { Progress } from "antd";
import type { Job } from "@/interface/job";
import { formatDuration } from "@/utils/format";

export const JobProgress = ({ job }: { job: Job }) => {
  const waitingMinutes = job.created_at
    ? Math.max(0, Math.round((Date.now() - new Date(job.created_at).getTime()) / 60000))
    : 0;
  const cancelled = job.status === "CANCELLED";
  const cancelling = job.status === "CANCELLING";
  const progressStatus =
    job.status === "FAILED"
      ? "exception"
      : job.status === "SUCCEEDED"
        ? "success"
        : cancelled
          ? "normal"
          : "active";
  return (
    <div className="job-progress" data-job-status={job.status}>
      <Progress
        percent={job.progress ?? 0}
        size="small"
        status={progressStatus}
        strokeColor={
          cancelled ? "#8c8c8c" : cancelling ? "#faad14" : undefined
        }
      />
      <div className="job-progress-meta">
        <span>{job.stage ?? "准备中"}</span>
        {job.waiting_reason && <span>{job.waiting_reason}</span>}
        {cancelled && <span>已取消</span>}
        {!cancelled && !job.waiting_reason && waitingMinutes > 0 && (
          <span>已运行 {formatDuration(waitingMinutes * 60)}</span>
        )}
      </div>
    </div>
  );
};

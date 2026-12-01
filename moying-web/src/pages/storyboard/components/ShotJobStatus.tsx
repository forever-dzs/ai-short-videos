import { App } from "antd";
import type { Job } from "@/interface/job";
import { JobProgress } from "@/components/job";
import { getWorkflowJobFeedback, useJobWatcher } from "@/hooks/job";

interface ShotJobStatusProps {
  jobId: string;
  label?: string;
  showMessages?: boolean;
  onTerminal?: (job: Job) => void;
}

export const ShotJobStatus = ({
  jobId,
  label,
  showMessages = true,
  onTerminal,
}: ShotJobStatusProps) => {
  const { message } = App.useApp();
  const query = useJobWatcher(jobId, {
    onTerminal: (job) => {
      if (showMessages) {
        if (job.status === "FAILED" || job.status === "CANCELLED") {
          const feedback = getWorkflowJobFeedback(job, {
            success: "任务执行完成",
            failure: "任务执行失败",
            cancelled: "任务已取消",
          });
          message[feedback.type](feedback.content);
        } else if (
          job.status === "SUCCEEDED" &&
          job.job_type === "IMAGE_GENERATION"
        ) {
          message.success("资产图生成完成");
        }
      }
      onTerminal?.(job);
    },
  });
  if (!query.data) return null;
  return (
    <div className="shot-job-status">
      {label && <span className="shot-job-label">{label}</span>}
      <JobProgress job={query.data} />
    </div>
  );
};

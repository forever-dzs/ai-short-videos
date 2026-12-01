import { CheckCircleFilled, CloseCircleFilled, LoadingOutlined } from "@ant-design/icons";
import { JobProgress } from "@/components/job";
import type { Job } from "@/interface/job";

export type CreateStepState = "idle" | "active" | "done" | "error";

interface CreateFlowStatusProps {
  steps: Array<{ key: string; label: string; state: CreateStepState }>;
  job: Job | null;
}

const iconForState = (state: CreateStepState) => {
  if (state === "done") return <CheckCircleFilled className="step-done" />;
  if (state === "active") return <LoadingOutlined className="step-active" />;
  if (state === "error") return <CloseCircleFilled className="step-error" />;
  return <span className="step-idle" />;
};

export const CreateFlowStatus = ({
  steps,
  job,
}: CreateFlowStatusProps) => (
  <div className="create-flow-card">
    <h3>创建流程</h3>
    <div className="create-steps">
      {steps.map((step) => (
        <div className="create-step" key={step.key}>
          {iconForState(step.state)}
          <span>{step.label}</span>
        </div>
      ))}
    </div>
    {job && (
      <div className="create-job-panel">
        <JobProgress job={job} />
      </div>
    )}
    <div className="create-flow-note">
      刷新页面后会先查询项目、小说与任务快照，不会自动重复提交。
    </div>
  </div>
);

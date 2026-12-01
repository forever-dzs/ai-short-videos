import { Tag } from "antd";
import {
  ASSET_TYPE_LABEL,
  JOB_STATUS_LABEL,
  LABEL_STATUS_LABEL,
  type AssetType,
  type JobStatus,
  type LabelStatus,
} from "@/interface/enums";

const jobColors: Record<JobStatus, string> = {
  PENDING: "default",
  QUEUED: "orange",
  RUNNING: "processing",
  WAITING_PROVIDER: "cyan",
  WAITING_REVIEW: "gold",
  CANCELLING: "warning",
  SUCCEEDED: "success",
  FAILED: "error",
  CANCELLED: "default",
};

export const JobStatusTag = ({ status }: { status: JobStatus }) => (
  <Tag color={jobColors[status]} className="status-tag">
    {JOB_STATUS_LABEL[status]}
  </Tag>
);

export const LabelStatusTag = ({ status }: { status: LabelStatus }) => (
  <Tag
    color={status === "APPLIED" ? "success" : status === "FAILED" ? "error" : "warning"}
    className="status-tag"
  >
    {LABEL_STATUS_LABEL[status]}
  </Tag>
);

export const AssetTypeTag = ({ type }: { type: AssetType }) => (
  <Tag color={type === "CHARACTER" ? "blue" : type === "SCENE" ? "cyan" : "gold"}>
    {ASSET_TYPE_LABEL[type]}
  </Tag>
);

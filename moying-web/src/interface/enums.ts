export const ASSET_TYPES = ["CHARACTER", "SCENE", "PROP"] as const;
export type AssetType = (typeof ASSET_TYPES)[number];

export const ASSET_TYPE_LABEL: Record<AssetType, string> = {
  CHARACTER: "角色",
  SCENE: "场景",
  PROP: "道具",
};

export const MODEL_TYPES = ["LLM", "IMAGE", "VIDEO"] as const;
export type ModelType = (typeof MODEL_TYPES)[number];

export const MODEL_TYPE_LABEL: Record<ModelType, string> = {
  LLM: "语言模型",
  IMAGE: "图片模型",
  VIDEO: "视频模型",
};

export const JOB_STATUSES = [
  "PENDING",
  "QUEUED",
  "RUNNING",
  "WAITING_PROVIDER",
  "WAITING_REVIEW",
  "CANCELLING",
  "SUCCEEDED",
  "FAILED",
  "CANCELLED",
] as const;
export type JobStatus = (typeof JOB_STATUSES)[number];
export const JOB_TERMINAL_STATUSES: JobStatus[] = [
  "SUCCEEDED",
  "FAILED",
  "CANCELLED",
];

export const JOB_STATUS_LABEL: Record<JobStatus, string> = {
  PENDING: "待执行",
  QUEUED: "排队中",
  RUNNING: "运行中",
  WAITING_PROVIDER: "等待供应商",
  WAITING_REVIEW: "等待审核",
  CANCELLING: "取消中",
  SUCCEEDED: "成功",
  FAILED: "失败",
  CANCELLED: "已取消",
};

export const ASSET_STATUSES = ["ACTIVE", "GENERATING", "FAILED"] as const;
export type AssetStatus = (typeof ASSET_STATUSES)[number];

export const LABEL_STATUSES = ["PENDING", "PROCESSING", "APPLIED", "FAILED"] as const;
export type LabelStatus = (typeof LABEL_STATUSES)[number];
export const LABEL_STATUS_LABEL: Record<LabelStatus, string> = {
  PENDING: "待标识",
  PROCESSING: "标识处理中",
  APPLIED: "已标识",
  FAILED: "标识失败",
};

export const ASPECT_RATIOS = ["9:16", "16:9", "1:1"] as const;
export type AspectRatio = (typeof ASPECT_RATIOS)[number];

export const DURATION_STRATEGIES = ["AI_ADAPTIVE", "FIXED"] as const;
export type DurationStrategy = (typeof DURATION_STRATEGIES)[number];
export const DURATION_STRATEGY_LABEL: Record<DurationStrategy, string> = {
  AI_ADAPTIVE: "AI 自适应",
  FIXED: "固定参考时长",
};

export const MODERATION_STATUSES = [
  "PENDING",
  "APPROVED",
  "NEEDS_REVISION",
  "REJECTED",
] as const;
export type ModerationStatus = (typeof MODERATION_STATUSES)[number];
export type ReviewStatus = ModerationStatus;

export const SHOT_STATUSES = [
  "DRAFT",
  "READY",
  "GENERATING",
  "COMPLETED",
  "FAILED",
] as const;
export type ShotStatus = (typeof SHOT_STATUSES)[number];

export const VIDEO_SEGMENT_STATUSES = [
  "PENDING",
  "PLANNED",
  "SUBMITTING",
  "WAITING_PROVIDER",
  "SUCCEEDED",
  "FAILED",
  "CANCELLED",
] as const;
export type VideoSegmentStatus = (typeof VIDEO_SEGMENT_STATUSES)[number];

export const EPISODE_VIDEO_STATUSES = [
  "COMPOSING",
  "PROCESSING_LABEL",
  "READY",
  "FAILED",
] as const;
export type EpisodeVideoStatus = (typeof EPISODE_VIDEO_STATUSES)[number];

export const MODEL_TEST_STATUSES = ["SUCCEEDED", "FAILED"] as const;
export type ModelTestStatus = (typeof MODEL_TEST_STATUSES)[number];

export const COST_SOURCES = ["ESTIMATED", "PROVIDER_REPORTED"] as const;
export type CostSource = (typeof COST_SOURCES)[number];

export const NOVEL_PARSE_STATUSES = [
  "UPLOADED",
  "PARSING",
  "PARSED",
  "FAILED",
] as const;
export type NovelParseStatus = (typeof NOVEL_PARSE_STATUSES)[number];

export const SCRIPT_STATUSES = ["DRAFT", "GENERATING", "READY", "FAILED"] as const;
export type ScriptStatus = (typeof SCRIPT_STATUSES)[number];

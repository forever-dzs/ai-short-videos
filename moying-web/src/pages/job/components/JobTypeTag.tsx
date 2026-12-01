import { Tag } from "antd";

const JOB_TYPE_LABEL: Record<string, string> = {
  GENERATE_SCRIPT: "剧本生成",
  SPLIT_EPISODES: "拆分剧集",
  SPLIT_SHOTS: "拆分分镜",
  IMAGE_GENERATION: "资产图",
  GENERATE_ASSET_IMAGE: "资产图",
  GENERATE_SHOT_VIDEO: "视频片段",
  GENERATE_EPISODE_VIDEO: "整集生成",
  COMPOSE_EPISODE_VIDEO: "整集合成",
};

export const JobTypeTag = ({ type }: { type: string }) => (
  <Tag color={type.includes("VIDEO") || type.includes("SYNTHESIZE") ? "purple" : type.includes("ASSET") || type.includes("IMAGE") ? "gold" : "blue"}>
    {JOB_TYPE_LABEL[type] ?? type}
  </Tag>
);
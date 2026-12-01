import type { DurationStrategy } from "@/interface/enums";

export interface UserPreferences {
  default_aspect_ratio: "9:16" | "16:9" | "1:1";
  default_episode_count: number;
  default_episode_duration_sec: number;
  default_shot_duration_sec: number;
  default_duration_strategy: DurationStrategy;
  script_revision_limit: number;
  episode_split_revision_limit: number;
  storyboard_revision_limit: number;
  analysis_depth: "FAST" | "STANDARD" | "DEEP";
  analysis_max_chunks: number;
  transient_retry_limit: number;
  retry_backoff_seconds: number;
  video_segment_strategy: "AUTO" | "PREFER_5S" | "PREFER_10S";
  asset_image_profile: "STANDARD" | "THREE_VIEW" | "SINGLE_VIEW";
}

export type UserPreferenceUpdatePayload = Partial<UserPreferences>;

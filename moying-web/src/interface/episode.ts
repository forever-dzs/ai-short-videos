import type { ISODateString, UUID } from "@/interface/common";
import type { DurationStrategy } from "@/interface/enums";

export interface Episode {
  id: UUID;
  script_id: UUID;
  episode_no: number;
  title: string;
  target_duration_sec: number;
  current_version: number;
  status: string;
  shot_total: number;
  video_shot_total: number;
  video_shot_completed: number;
  video_segment_total: number;
  video_segment_completed: number;
  episode_video_total: number;
  progress: number | null;
  created_at: ISODateString;
  updated_at: ISODateString;
}

export interface EpisodeDetail extends Episode {
  source_script_version_id: UUID | null;
  content_markdown: string;
  content_json: unknown;
  content_hash: string;
}

export interface EpisodeVersion {
  id: UUID;
  episode_id: UUID;
  version: number;
  content_markdown: string;
  content_json: unknown;
  content_hash: string;
  target_duration_sec: number;
  source_script_version_id: UUID | null;
  created_at: ISODateString;
}

export interface EpisodeListParams {
  page?: number;
  page_size?: number;
}

export interface SaveEpisodePayload {
  content_markdown: string;
  target_duration_sec: number;
  base_version: number;
  title?: string;
}

export interface SplitShotsPayload {
  episode_version: number;
  target_duration_sec: number;
  default_shot_duration_sec: number;
  duration_strategy: DurationStrategy;
  reset_downstream?: boolean;
}

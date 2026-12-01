import type { ISODateString, UUID } from "@/interface/common";
import type {
  AspectRatio,
  EpisodeVideoStatus,
  LabelStatus,
  VideoSegmentStatus,
} from "@/interface/enums";

export interface VideoGenerationBatch {
  id: UUID;
  user_id: UUID;
  project_id: UUID;
  episode_id: UUID;
  source_episode_version_id: UUID;
  job_id: UUID | null;
  retry_of_batch_id: UUID | null;
  status: string;
  aspect_ratio: AspectRatio | null;
  segment_total: number;
  segment_completed: number;
  input_snapshot: Record<string, unknown>;
  created_at: ISODateString;
  updated_at: ISODateString;
}

export interface VideoSegment {
  id: UUID;
  generation_batch_id: UUID;
  project_id: UUID;
  episode_id: UUID;
  shot_id: UUID;
  shot_version_id: UUID;
  segment_no: number;
  name: string;
  provider_task_id: UUID | null;
  media_object_id: UUID | null;
  duration_sec: number | null;
  aspect_ratio: AspectRatio;
  preview_url: string | null;
  thumbnail_url: string | null;
  status: VideoSegmentStatus;
  label_status: LabelStatus;
  created_at: ISODateString;
  updated_at: ISODateString;
}

export interface EpisodeVideo {
  id: UUID;
  project_id: UUID;
  episode_id: UUID;
  generation_batch_id: UUID;
  name: string;
  media_object_id: UUID | null;
  preview_url: string | null;
  thumbnail_url: string | null;
  width: number | null;
  height: number | null;
  aspect_ratio: AspectRatio;
  duration_sec: number | null;
  codec: string | null;
  status: EpisodeVideoStatus;
  label_status: LabelStatus;
  downloadable: boolean;
  created_at: ISODateString;
  updated_at: ISODateString;
}

export type VideoLibraryItem =
  | { resource_type: "SEGMENT"; data: VideoSegment }
  | { resource_type: "EPISODE_VIDEO"; data: EpisodeVideo };

export interface VideoListParams {
  script_id?: UUID;
  episode_id?: UUID;
  shot_id?: UUID;
  resource_type?: "SEGMENT" | "EPISODE_VIDEO";
  page?: number;
  page_size?: number;
}

export interface DownloadTicket {
  download_url: string;
  expires_at: ISODateString;
  filename: string;
  mime_type: string;
  size_bytes: number | null;
}

export interface GenerateEpisodeVideoRequest {
  episode_version_id: UUID;
  model_config_id: UUID;
  shot_ids?: UUID[] | null;
  allow_split?: boolean;
  aspect_ratio: AspectRatio;
  generation_strategy: string | null;
  prompt_override: string | null;
  force_new_batch: boolean;
}

export interface ComposeEpisodeVideoRequest {
  segment_ids: UUID[];
  audio_media_object_id: UUID | null;
  resolution: string;
  frame_rate: number;
  audio_strategy: string | null;
  subtitle_enabled: boolean;
  subtitle_media_object_id: UUID | null;
}

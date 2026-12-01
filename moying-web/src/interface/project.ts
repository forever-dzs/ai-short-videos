import type { ISODateString, UUID } from "@/interface/common";
import type { CurrencyCost } from "@/interface/cost";

export interface ProjectOverview {
  project_id: UUID;
  episode_total: number;
  episode_completed: number;
  storyboard_episode_completed: number;
  shot_total: number;
  video_shot_total: number;
  video_shot_completed: number;
  video_segment_total: number;
  video_segment_completed: number;
  episode_video_total: number;
  asset_total: number;
  progress: number | null;
  cost_by_currency: CurrencyCost[];
  updated_at: ISODateString;
}

export interface Project {
  id: UUID;
  name: string;
  description: string | null;
  status: "ACTIVE" | "ARCHIVED";
  novel_name: string | null;
  episode_total: number;
  episode_completed: number;
  storyboard_episode_completed: number;
  shot_total: number;
  video_shot_total: number;
  video_shot_completed: number;
  video_segment_total: number;
  video_segment_completed: number;
  episode_video_total: number;
  asset_total: number;
  progress: number | null;
  cost_by_currency: CurrencyCost[];
  created_at: ISODateString;
  updated_at: ISODateString;
  deleted_at: ISODateString | null;
}

export interface ProjectListParams {
  page?: number;
  page_size?: number;
  keyword?: string;
  status?: Project["status"];
  sort?: "created_at_desc" | "updated_at_desc" | "name_asc";
}

export interface ProjectCreatePayload {
  name: string;
  description: string | null;
}

export interface ProjectUpdatePayload {
  name?: string;
  description?: string | null;
  status?: Project["status"];
}

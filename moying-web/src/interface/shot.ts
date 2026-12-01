import type { ISODateString, UUID } from "@/interface/common";
import type {
  AspectRatio,
  AssetType,
  ReviewStatus,
  ShotStatus,
} from "@/interface/enums";

export type AssetReferenceStatus =
  | "ACTIVE"
  | "ASSET_DELETED"
  | "NO_IMAGE"
  | "MEDIA_UNAVAILABLE";
export type ShotAssetRelationSource = "SHOT" | "REFERENCE";

export interface ShotAssetRef {
  id: UUID;
  asset_id: UUID;
  asset_version_id: UUID;
  asset_type: AssetType;
  asset_name: string;
  asset_prompt: string | null;
  asset_description: string | null;
  relation_type: string;
  relation_source: ShotAssetRelationSource;
  thumbnail_url: string | null;
  prompt_reference_enabled: boolean;
  reference_status: AssetReferenceStatus;
}

export interface Shot {
  id: UUID;
  project_id: UUID;
  episode_id: UUID;
  shot_no: number;
  title: string | null;
  status: ShotStatus;
  current_version: number;
  review_status: ReviewStatus;
  scene_description: string;
  current_version_id: UUID | null;
  dialogue: string | null;
  duration_sec: number;
  camera_movement: string | null;
  image_prompt: string | null;
  video_prompt: string | null;
  shot_size: string | null;
  has_video: boolean;
  video_count: number;
  assets: ShotAssetRef[];
  created_at: ISODateString;
  updated_at: ISODateString;
}

export interface ShotVersion {
  id: UUID;
  shot_id: UUID;
  version: number;
  scene_description: string;
  dialogue: string | null;
  camera_movement: string | null;
  image_prompt: string | null;
  video_prompt: string | null;
  video_prompt_override: string | null;
  duration_sec: number;
  shot_size: string | null;
  review_status: ReviewStatus;
  source_episode_version_id: UUID | null;
  content_hash: string;
  created_at: ISODateString;
}

/** GET /shots/{id} aggregate response. */
export interface ShotDetail {
  shot: Shot;
  version: ShotVersion;
  video_prompt_preview: string;
  review_history: ShotVersion[];
}

export interface ShotListParams {
  page?: number;
  page_size?: number;
}

export interface UpdateShotPayload {
  scene_description: string;
  dialogue: string | null;
  camera_movement: string | null;
  image_prompt: string | null;
  video_prompt: string | null;
  duration_sec: number;
  shot_size?: string | null;
  base_version: number;
}

/** PUT /shots/{id}/prompt */
export interface UpdateShotPromptPayload {
  video_prompt: string;
  base_version: number;
  use_default?: boolean;
  reference_asset_version_ids?: string[];
}

export interface BindShotAssetsPayload {
  base_version: number;
  asset_ids: string[];
}

/** POST /assets/{id}/generate-image */
export interface GenerateAssetImagePayload {
  model_config_id: UUID | null;
  /** Base visual prompt. The server adds the asset-type layout rules. */
  prompt: string;
  force_new_version: boolean;
}

/** POST /shots/{id}/generate-video */
export interface GenerateVideoPayload {
  aspect_ratio: AspectRatio;
}

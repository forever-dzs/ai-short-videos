import type { ISODateString, UUID } from "@/interface/common";
import type { AssetStatus, AssetType } from "@/interface/enums";

export interface Asset {
  id: UUID;
  project_id: UUID;
  source_script_id: UUID | null;
  script_title: string | null;
  asset_type: AssetType;
  name: string;
  description: string | null;
  current_version: number;
  current_version_id: UUID | null;
  reference_count: number;
  thumbnail_url: string | null;
  status: AssetStatus;
  created_at: ISODateString;
  updated_at: ISODateString;
}

export interface AssetGenerationItem {
  asset_id: UUID;
  asset_type: AssetType;
  asset_name: string;
  prompt: string;
}

export interface AssetVersion {
  id: UUID;
  asset_id: UUID;
  version: number;
  prompt: string;
  media_object_id: UUID | null;
  metadata: Record<string, unknown>;
  generation_job_id: UUID | null;
  thumbnail_url: string;
  width: number | null;
  height: number | null;
  created_at: ISODateString;
}

export interface AssetReference {
  shot_id: UUID;
  episode_id: UUID;
  episode_no: number;
  shot_no: number;
  asset_version_id: UUID;
}

export interface AssetListParams {
  asset_type?: AssetType;
  project_id?: UUID;
  script_id?: UUID;
  shot_id?: UUID;
  keyword?: string;
  has_image?: boolean;
  page?: number;
  page_size?: number;
}

export interface AssetCreatePayload {
  project_id: UUID;
  source_script_id: UUID | null;
  asset_type: AssetType;
  name: string;
  description: string;
  prompt: string | null;
  metadata: Record<string, unknown>;
}

export interface AssetImageUploadCreatePayload {
  project_id: UUID;
  source_script_id: UUID | null;
  asset_type: AssetType;
  name: string;
  description: string | null;
  metadata: Record<string, unknown>;
  filename: string;
  content_type: string;
  size_bytes: number;
}

export interface CompleteAssetImageUploadPayload {
  media_object_id: UUID;
  size_bytes: number;
  content_type: string;
}

export interface AssetImageUploadTicket {
  asset_id: UUID;
  asset_version_id: UUID;
  media_object_id: UUID;
  upload_url: string;
  upload_method: string;
  upload_headers: Record<string, string>;
  expires_at: ISODateString;
}

export interface AssetUpdatePayload {
  name?: string;
  description?: string | null;
}

export interface AssetImageDeleteItemResult {
  asset_id: UUID;
  status: "DELETED" | "REJECTED";
  message: string;
}

export interface AssetImageDeleteBatchResult {
  items: AssetImageDeleteItemResult[];
  summary: {
    total_count: number;
    deleted_count: number;
    rejected_count: number;
    media_deleted: number;
  };
}

import type { ISODateString, ResourceType, UUID } from "@/interface/common";

export type RecycleBinStatus = "RECOVERABLE" | "EXPIRING" | "EXPIRED";

export interface RecycleBinItem {
  batch_id: UUID;
  root_resource_type: ResourceType;
  root_resource_id: UUID;
  root_name: string;
  project_id: UUID | null;
  project_name: string | null;
  thumbnail_url: string | null;
  deleted_at: ISODateString;
  purge_after: ISODateString | null;
  remaining_seconds: number | null;
  item_counts: Record<string, number>;
  deleted_by: UUID | null;
  restorable: boolean;
  blocked_reason: string | null;
  status: RecycleBinStatus;
}

export interface RecycleBinResource {
  resource_type: string;
  resource_id: UUID;
  cascade: boolean;
}

export interface RecycleBinDetail extends RecycleBinItem {
  items: RecycleBinResource[];
}

export interface RecycleBinListParams {
  page?: number;
  page_size?: number;
  resource_type?: ResourceType;
  project_id?: UUID;
  keyword?: string;
  status?: RecycleBinStatus;
}

export interface BatchRestorePayload {
  items: Array<{
    resource_type: ResourceType;
    resource_id: UUID;
  }>;
}

export interface BatchRestoreSummary {
  total_count: number;
  restored_count: number;
  rejected_count: number;
  pending_count: number;
}

export interface BatchRestoreResult {
  items: Array<{
    resource_type: ResourceType;
    resource_id: UUID;
    status: "RESTORED" | "REJECTED" | "PENDING";
    restored_at?: ISODateString | null;
    error_code: string | null;
    message: string;
  }>;
  summary: BatchRestoreSummary;
}

export interface PermanentDeletePayload {
  batch_ids: UUID[];
}

export interface PermanentDeleteItemResult {
  batch_id: UUID;
  root_resource_type: ResourceType | null;
  root_resource_id: UUID | null;
  status: "DELETED" | "REJECTED";
  message: string;
  error_code: string | null;
  media_deleted: number;
}

export interface PermanentDeleteBatchResult {
  items: PermanentDeleteItemResult[];
  summary: {
    total_count: number;
    deleted_count: number;
    rejected_count: number;
  };
}

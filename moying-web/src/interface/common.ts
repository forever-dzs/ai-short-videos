export type UUID = string;
export type ISODateString = string;

export interface ApiResponse<T> {
  code: number;
  message: string;
  data: T;
}

export interface ApiErrorData {
  error_code: string;
  retryable: boolean;
  details?: Record<string, unknown>;
  trace_id?: string;
}

export interface ApiErrorResponse {
  code: number;
  message: string;
  data: ApiErrorData | null;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface ListParams {
  page?: number;
  page_size?: number;
  order_by?: string;
}

export type ResourceType =
  | "PROJECT"
  | "SCRIPT"
  | "EPISODE"
  | "SHOT"
  | "ASSET"
  | "VIDEO_GENERATION_BATCH"
  | "VIDEO_SEGMENT"
  | "EPISODE_VIDEO";

export interface BatchDeleteItem {
  resource_type: ResourceType;
  resource_id: UUID;
  confirm_preserve_references?: boolean;
}

export interface BatchDeleteRequest {
  items: BatchDeleteItem[];
}

export type DeleteStatus = "DELETED" | "PENDING" | "REJECTED";
export type RestoreStatus = "RESTORED" | "PENDING" | "REJECTED";
export type PendingReason =
  | "WAITING_JOB_CANCELLATION"
  | "WAITING_PROVIDER_CANCELLATION"
  | "WAITING_MEDIA_REFERENCE_SCAN";

export interface DeleteResult {
  resource_type: ResourceType;
  resource_id: UUID;
  status: DeleteStatus;
  pending_reason: PendingReason | null;
  error_code: string | null;
  message: string;
  deletion_batch_id: UUID | null;
  parent_resource_id: UUID | null;
  cascade: boolean;
}

export interface BatchDeleteSummary {
  total_count: number;
  deleted_count: number;
  rejected_count: number;
  pending_count: number;
}

export interface BatchDeleteResult {
  items: DeleteResult[];
  summary: BatchDeleteSummary;
}

export interface RestoreResult {
  resource_type: ResourceType;
  resource_id: UUID;
  status: RestoreStatus;
  restored_at?: ISODateString | null;
  error_code: string | null;
  message: string;
}

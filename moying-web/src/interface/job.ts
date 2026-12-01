import type { ISODateString, UUID } from "@/interface/common";
import type { JobStatus, ModelType } from "@/interface/enums";
import type { CurrencyCost } from "@/interface/cost";

export interface Job {
  id: UUID;
  user_id?: UUID;
  project_id: UUID | null;
  job_type: string;
  status: JobStatus;
  progress: number | null;
  stage: string | null;
  waiting_reason: string | null;
  attempt_no: number;
  max_attempts: number;
  parent_job_id: UUID | null;
  retryable: boolean;
  has_retry_child: boolean;
  retry_child_job_id: UUID | null;
  retry_resolved_by_job_id?: UUID | null;
  retry_resolved_at?: ISODateString | null;
  input_summary: Record<string, unknown>;
  output_payload?: Record<string, unknown> | null;
  error_code: string | null;
  error_message: string | null;
  created_at: ISODateString;
  started_at: ISODateString | null;
  finished_at: ISODateString | null;
  updated_at?: ISODateString;
}

export interface JobListParams {
  status?: JobStatus;
  job_type?: string;
  project_id?: UUID;
  failed_only?: boolean;
  include_resolved_failures?: boolean;
  created_from?: ISODateString;
  created_to?: ISODateString;
  page?: number;
  page_size?: number;
}

export interface JobAttempt {
  id: UUID;
  job_id: UUID;
  attempt_no: number;
  worker_id: string | null;
  status: string;
  stage: string | null;
  error_code: string | null;
  error_message: string | null;
  started_at: ISODateString | null;
  finished_at: ISODateString | null;
  created_at: ISODateString;
}

export interface JobEventData {
  job_id?: UUID;
  project_id?: UUID | null;
  status?: JobStatus;
  progress?: number | null;
  stage?: string;
  waiting_reason?: string | null;
  error_code?: string | null;
  ts: string;
}

export interface JobAccepted {
  job_id: UUID;
  status: JobStatus;
  accepted_at: ISODateString;
}

export interface JobAcceptedList {
  items: JobAccepted[];
  total: number;
}

export interface BatchJobPayload {
  job_ids: UUID[];
}

export interface BatchJobItem {
  job_id: UUID;
  success: boolean;
  job: Job | null;
  error_code: string | null;
  message: string;
}

export interface BatchJobResult {
  items: BatchJobItem[];
}

export interface JobStats {
  total_count: number;
  running_count: number;
  queued_count: number;
  pending_count: number;
  waiting_provider_count: number;
  waiting_review_count: number;
  failed_today_count: number;
  today_cost: {
    by_currency: CurrencyCost[];
  };
}

export interface JobCompensationResult {
  items: JobEvent[];
  next_after_id: string | null;
  has_more: boolean;
}

export interface JobEvent {
  id: string;
  event: string;
  data: JobEventData;
}

export interface JobTypeOption {
  value: string;
  label: string;
  model_type: ModelType | null;
}

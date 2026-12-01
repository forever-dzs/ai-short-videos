import type { ISODateString, UUID } from "@/interface/common";

export type ReplacementKind = "RESET_STORYBOARD" | "RESET_EPISODES";

export interface ReplacementHistoryItem {
  batch_id: UUID;
  kind: ReplacementKind;
  root_name: string;
  project_id: UUID;
  script_id: UUID | null;
  episode_id: UUID | null;
  parent_batch_id: UUID | null;
  created_at: ISODateString;
  purge_after: ISODateString | null;
  remaining_seconds: number | null;
  item_counts: Record<string, number>;
  source_job_id: UUID | null;
  dependent_count: number;
  restorable: boolean;
  blocked_reason: string | null;
}

export interface ReplacementRestoreResult {
  restored_batch_id: UUID;
  archived_current_batch_id: UUID | null;
  message: string;
}

export interface ReplacementDeleteResult {
  batch_id: UUID;
  deleted_batch_count: number;
  message: string;
}

export interface ApiError {
  code: string;
  message: string;
  retryable: boolean;
  details?: Record<string, unknown>;
  trace_id?: string;
  status?: number;
  retry_after?: number;
}

export interface ValidationErrorDetail {
  field: string;
  message: string;
}

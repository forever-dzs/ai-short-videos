import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { getJob } from "@/api/job";
import { eventBus } from "@/events";
import type { Job } from "@/interface/job";
import { JOB_TERMINAL_STATUSES } from "@/interface/enums";
import { isApiError } from "@/utils/errorCode";

export const JOB_POLL_INTERVAL_MS = 5_000;

const jobWasNotFound = (error: unknown): boolean =>
  isApiError(error) &&
  (error.code === "RESOURCE_NOT_FOUND" || error.status === 404);

export const shouldPollJob = (
  job: Job | undefined,
  error?: unknown,
): boolean =>
  !jobWasNotFound(error) &&
  (!job || !JOB_TERMINAL_STATUSES.includes(job.status));

interface UseJobWatcherOptions {
  enabled?: boolean;
  onUpdate?: (job: Job) => void;
  onTerminal?: (job: Job) => void;
}

export const useJobWatcher = (
  jobId: string | null,
  options: UseJobWatcherOptions = {},
) => {
  const queryClient = useQueryClient();
  const terminalCallback = useRef(options.onTerminal);
  terminalCallback.current = options.onTerminal;
  const updateCallback = useRef(options.onUpdate);
  updateCallback.current = options.onUpdate;
  const enabled = options.enabled ?? true;
  const query = useQuery({
    queryKey: ["job", jobId],
    queryFn: ({ signal }) => getJob(jobId as string, signal),
    enabled: Boolean(jobId) && enabled,
    retry: (failureCount, error) =>
      !jobWasNotFound(error) && failureCount < 1,
    refetchInterval: (query) =>
      shouldPollJob(query.state.data, query.state.error)
        ? JOB_POLL_INTERVAL_MS
        : false,
    refetchIntervalInBackground: true,
    refetchOnWindowFocus: false,
  });

  useEffect(() => {
    if (!jobId || !enabled) return undefined;
    return eventBus.subscribe(jobId, (event) => {
      queryClient.setQueryData<Job>(["job", jobId], (current) =>
        current
          ? {
              ...current,
              status: event.data.status ?? current.status,
              progress: event.data.progress ?? current.progress,
              stage: event.data.stage ?? current.stage,
              waiting_reason:
                event.data.waiting_reason !== undefined
                  ? event.data.waiting_reason
                  : current.waiting_reason,
              error_code:
                event.data.error_code !== undefined
                  ? event.data.error_code
                  : current.error_code,
            }
          : current,
      );
    });
  }, [enabled, jobId, queryClient]);

  useEffect(() => {
    const job = query.data;
    if (!job) return;
    updateCallback.current?.(job);
    if (JOB_TERMINAL_STATUSES.includes(job.status)) {
      terminalCallback.current?.(job);
    }
  }, [query.data]);

  return query;
};

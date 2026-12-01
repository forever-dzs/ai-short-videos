import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type { Page } from "@/interface/common";
import type { Job } from "@/interface/job";
import { JOB_TERMINAL_STATUSES } from "@/interface/enums";
import { eventBus } from "@/events";

const KNOWN_JOB_EVENTS = new Set([
  "job.created",
  "job.queued",
  "job.started",
  "job.progress",
  "job.stage_changed",
  "job.waiting_review",
  "job.cancelling",
  "job.succeeded",
  "job.failed",
  "job.cancelled",
  "asset.created",
  "video.created",
]);

const ACTIVE_WORKFLOW_REFRESH_EVENTS = new Set([
  "job.created",
  "job.queued",
  "job.cancelling",
  "job.succeeded",
  "job.failed",
  "job.cancelled",
]);

export const useGlobalJobEvents = (): void => {
  const queryClient = useQueryClient();

  useEffect(() => {
    const terminalHandled = new Set<string>();
    eventBus.start();
    const unsubscribe = eventBus.subscribeAll((event) => {
      if (!KNOWN_JOB_EVENTS.has(event.event)) {
        // Q-5 未冻结时，未知事件按权限变化兜底重新拉取用户。
        void queryClient.invalidateQueries({ queryKey: ["me"] });
      }
      const jobId = event.data.job_id;
      if (!jobId) {
        if (event.event === "asset.created" || event.event === "video.created") {
          void queryClient.invalidateQueries({ queryKey: ["assets"] });
          void queryClient.invalidateQueries({ queryKey: ["videos"] });
        }
        return;
      }

      if (ACTIVE_WORKFLOW_REFRESH_EVENTS.has(event.event)) {
        void queryClient.invalidateQueries({
          queryKey: ["jobs", "active-workflow"],
        });
      }

      queryClient.setQueriesData<Page<Job>>({ queryKey: ["jobs"] }, (current) => {
        if (!current || !Array.isArray(current.items)) return current;
        return {
          ...current,
          items: current.items.map((job) =>
            job.id === jobId
              ? {
                  ...job,
                  status: event.data.status ?? job.status,
                  progress: event.data.progress ?? job.progress,
                  stage: event.data.stage ?? job.stage,
                  waiting_reason:
                    event.data.waiting_reason !== undefined
                      ? event.data.waiting_reason
                      : job.waiting_reason,
                  error_code:
                    event.data.error_code !== undefined
                      ? event.data.error_code
                      : job.error_code,
                }
              : job,
          ),
        };
      });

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
            }
          : current,
      );

      const status = event.data.status;
      if (
        status &&
        JOB_TERMINAL_STATUSES.includes(status) &&
        !terminalHandled.has(`${jobId}:${status}`)
      ) {
        terminalHandled.add(`${jobId}:${status}`);
        void queryClient.invalidateQueries({ queryKey: ["projects"] });
        void queryClient.invalidateQueries({ queryKey: ["project"] });
        void queryClient.invalidateQueries({ queryKey: ["shots"] });
        void queryClient.invalidateQueries({ queryKey: ["assets"] });
        void queryClient.invalidateQueries({ queryKey: ["videos"] });
        void queryClient.invalidateQueries({ queryKey: ["episodes"] });
      }
    });


    const onCursorExpired = () => {
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
      void queryClient.invalidateQueries({ queryKey: ["job"] });
    };
    window.addEventListener("moying:event-cursor-expired", onCursorExpired);

    return () => {
      unsubscribe();
      window.removeEventListener("moying:event-cursor-expired", onCursorExpired);
      eventBus.stop();
    };
  }, [queryClient]);
};

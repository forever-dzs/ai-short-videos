import { useQuery, useQueryClient } from "@tanstack/react-query";
import { getActiveJobs } from "@/api/job";
import { useJobWatcher } from "@/hooks/job/useJobWatcher";
import type { Job } from "@/interface/job";

export interface WorkflowJobScope {
  scriptId?: string | null;
  episodeId?: string | null;
}

interface UseActiveWorkflowJobsOptions {
  enabled?: boolean;
  jobTypes?: readonly string[];
}

interface UseActiveWorkflowJobOptions extends UseActiveWorkflowJobsOptions {
  onTerminal?: (job: Job) => void;
}

export const activeWorkflowJobsQueryKey = (scope: WorkflowJobScope) =>
  [
    "jobs",
    "active-workflow",
    scope.scriptId ?? null,
    scope.episodeId ?? null,
  ] as const;

export const selectActiveWorkflowJobs = (
  jobs: Job[] | undefined,
  jobTypes?: readonly string[],
): Job[] => {
  const allowedTypes = jobTypes?.length ? new Set(jobTypes) : null;
  return [...(jobs ?? [])]
    .filter((job) => !allowedTypes || allowedTypes.has(job.job_type))
    .sort((left, right) => right.created_at.localeCompare(left.created_at));
};

export const invalidateActiveWorkflowJobs = (
  queryClient: ReturnType<typeof useQueryClient>,
  scope: WorkflowJobScope,
) => queryClient.invalidateQueries({ queryKey: activeWorkflowJobsQueryKey(scope) });

export const useActiveWorkflowJobs = (
  scope: WorkflowJobScope,
  options: UseActiveWorkflowJobsOptions = {},
) => {
  const enabled =
    (options.enabled ?? true) && Boolean(scope.scriptId || scope.episodeId);
  const query = useQuery({
    queryKey: activeWorkflowJobsQueryKey(scope),
    queryFn: () =>
      getActiveJobs({
        script_id: scope.scriptId ?? undefined,
        episode_id: scope.episodeId ?? undefined,
      }),
    enabled,
    staleTime: 0,
    refetchOnMount: "always",
    refetchOnWindowFocus: false,
  });
  const jobs = selectActiveWorkflowJobs(query.data, options.jobTypes);
  return {
    query,
    jobs,
    activeJob: jobs[0] ?? null,
  };
};

export const useActiveWorkflowJob = (
  scope: WorkflowJobScope,
  options: UseActiveWorkflowJobOptions = {},
) => {
  const queryClient = useQueryClient();
  const jobsState = useActiveWorkflowJobs(scope, options);
  const activeJob = jobsState.activeJob;
  const jobQuery = useJobWatcher(activeJob?.id ?? null, {
    enabled: activeJob !== null,
    onTerminal: (job) => {
      void invalidateActiveWorkflowJobs(queryClient, scope);
      options.onTerminal?.(job);
    },
  });
  return {
    ...jobsState,
    jobQuery,
    currentJob: jobQuery.data ?? activeJob,
  };
};

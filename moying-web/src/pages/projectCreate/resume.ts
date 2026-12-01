import type { Job } from "@/interface/job";

export interface CreateFlowResume {
  phase: "parsing" | "generating";
  job: Job;
}

export const selectCreateFlowResume = (
  jobs: Job[] | undefined,
): CreateFlowResume | null => {
  const active = [...(jobs ?? [])].sort((left, right) =>
    right.created_at.localeCompare(left.created_at),
  );
  const scriptJob = active.find((job) => job.job_type === "GENERATE_SCRIPT");
  if (scriptJob) return { phase: "generating", job: scriptJob };
  const parseJob = active.find((job) => job.job_type === "PARSE_NOVEL");
  if (parseJob) return { phase: "parsing", job: parseJob };
  return null;
};

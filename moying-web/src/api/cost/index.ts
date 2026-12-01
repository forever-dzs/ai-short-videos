import type { CostRecord, CostSummary } from "@/interface/cost";
import type { Page } from "@/interface/common";
import { get } from "@/http";

export const getCostSummary = (
  range: CostSummary["range"],
): Promise<CostSummary> =>
  get<CostSummary>("/costs/summary", { range });

export const getProjectCosts = (projectId: string): Promise<CostRecord[]> =>
  get<Page<CostRecord>>(`/projects/${projectId}/costs`, {
    page: 1,
    page_size: 100,
  }).then((page) => page.items);

export const getJobCosts = (jobId: string): Promise<CostRecord[]> =>
  get<Page<CostRecord>>(`/jobs/${jobId}/costs`, {
    page: 1,
    page_size: 100,
  }).then((page) => page.items);

export const getCosts = (params: {
  project_id?: string;
  job_id?: string;
  model_type?: string;
  source?: string;
  from?: string;
  to?: string;
  page?: number;
  page_size?: number;
}): Promise<Page<CostRecord>> =>
  get<Page<CostRecord>>("/costs", params as Record<string, unknown>);

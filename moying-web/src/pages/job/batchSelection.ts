export const isWholeSelectionEligible = <T extends { id: string }>(
  selectedIds: string[],
  selectedJobs: T[],
  isEligible: (job: T) => boolean,
): boolean =>
  selectedIds.length > 0 &&
  selectedJobs.length === selectedIds.length &&
  selectedJobs.every(isEligible);

export const selectionContainsRetriedJobs = (
  jobs: Array<{ status: string; has_retry_child: boolean }>,
): boolean =>
  jobs.some((job) => job.status === "FAILED" && job.has_retry_child);

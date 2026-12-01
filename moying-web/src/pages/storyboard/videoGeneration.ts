import type { ModelConfig } from "@/interface/modelConfig";
import type { JobStatus } from "@/interface/enums";
import type { Job } from "@/interface/job";

export const activeVideoJobIdsByShot = (
  jobs: Job[],
  episodeId: string | undefined,
  activeStatuses: JobStatus[],
): Record<string, string> => {
  const map: Record<string, string> = {};
  jobs.forEach((job) => {
    if (
      job.job_type !== "VIDEO_GENERATION_BATCH" ||
      job.input_summary.episode_id !== episodeId ||
      !activeStatuses.includes(job.status)
    ) {
      return;
    }
    const shotIds = job.input_summary.shot_ids;
    if (!Array.isArray(shotIds)) return;
    shotIds.forEach((shotId) => {
      if (typeof shotId === "string" && !map[shotId]) {
        map[shotId] = job.id;
      }
    });
  });
  return map;
};

export const shouldConfirmVideoSplit = (
  model: Pick<
    ModelConfig,
    "supported_video_durations" | "max_video_duration_sec"
  > | null,
  durationSec: number,
): boolean => {
  const maximum =
    model?.max_video_duration_sec ??
    (model?.supported_video_durations?.length
      ? Math.max(...model.supported_video_durations)
      : null);
  return Boolean(
    (model?.supported_video_durations?.length &&
      !model.supported_video_durations.includes(durationSec)) ||
      (maximum != null && durationSec > maximum),
  );
};

export const videoSplitLimitText = (
  model: Pick<
    ModelConfig,
    "supported_video_durations" | "max_video_duration_sec"
  > | null,
): string => {
  const maximum =
    model?.max_video_duration_sec ??
    (model?.supported_video_durations?.length
      ? Math.max(...model.supported_video_durations)
      : null);
  return maximum == null
    ? "当前模型无法生成该镜头时长"
    : `当前模型最多支持单镜头时长 ${maximum} 秒`;
};

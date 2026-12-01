import type { Job } from "@/interface/job";
import type { VideoSegment } from "@/interface/video";
import { db } from "@/mock/data/db";
import { newId } from "@/mock/utils";

let eventSequence = 1000;
const cancellationTicks = new Map<string, number>();

const finishJob = (job: Job): void => {
  job.status = "SUCCEEDED";
  job.progress = 100;
  job.stage = "已完成";
  job.finished_at = new Date().toISOString();
  job.retryable = false;
  const shotId = job.input_summary.shot_id;

  if (job.job_type === "GENERATE_SCRIPT") {
    const scriptId = job.input_summary.script_id;
    if (typeof scriptId === "string") {
      const script = db.scripts.find((item) => item.id === scriptId);
      if (script) {
        script.status = "READY";
        script.updated_at = job.finished_at;
      }
    }
  }

  if (job.job_type === "IMAGE_GENERATION" || job.job_type === "GENERATE_ASSET_IMAGE") {
    const assetId = job.input_summary.asset_id;
    if (typeof assetId === "string") {
      const asset = db.assets.find((item) => item.id === assetId);
      if (asset) {
        asset.status = "ACTIVE";
        asset.current_version += 1;
        asset.current_version_id = newId(`asset-version-${asset.id}`);
        asset.updated_at = job.finished_at;
      }
    }
  }

  if (job.job_type === "GENERATE_SHOT_VIDEO" && typeof shotId === "string") {
    const shot = db.shots.find((item) => item.id === shotId);
    const existing = db.videos.find(
      (item) => item.shot_id === shotId && item.status === "WAITING_PROVIDER",
    );
    if (shot && existing) {
      existing.status = "SUCCEEDED";
      existing.label_status = "APPLIED";
      existing.media_object_id = newId("media");
      existing.preview_url =
        "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4";
      existing.updated_at = job.finished_at;
      shot.updated_at = job.finished_at;
    }
  }
};

export const tickMockJobs = (): void => {
  db.jobs.forEach((job) => {
    if (job.status === "PENDING") {
      job.status = "QUEUED";
      job.stage = "排队中";
      job.waiting_reason = "等待可用执行槽位";
      return;
    }
    if (job.status === "QUEUED") {
      job.status = "RUNNING";
      job.started_at = new Date().toISOString();
      job.stage = "开始执行";
      job.waiting_reason = null;
      return;
    }
    if (job.status === "CANCELLING") {
      const ticks = (cancellationTicks.get(job.id) ?? 0) + 1;
      cancellationTicks.set(job.id, ticks);
      if (ticks >= 4) {
        job.status = "CANCELLED";
        job.stage = "已取消";
        job.finished_at = new Date().toISOString();
        job.waiting_reason = null;
        cancellationTicks.delete(job.id);
      }
      return;
    }
    if (job.status === "WAITING_PROVIDER" || job.status === "WAITING_REVIEW") {
      return;
    }
    if (job.status !== "RUNNING") return;
    job.progress = Math.min(100, (job.progress ?? 0) + 9);
    job.stage =
      (job.progress ?? 0) < 35
        ? "准备生成"
        : (job.progress ?? 0) < 75
          ? "模型生成中"
          : "结果校验与落库";
    if ((job.progress ?? 0) >= 100) finishJob(job);
  });
};

export const nextEventId = (): string => {
  eventSequence += 1;
  return String(eventSequence);
};

export const addMockJob = (job: Job): void => {
  db.jobs.unshift(job);
};

export const addMockVideoForShot = (job: Job, shotId: string): void => {
  const shot = db.shots.find((item) => item.id === shotId);
  if (!shot) return;
  const episode = db.episodes.find((item) => item.id === shot.episode_id);
  if (!episode) return;
  const batch = db.video_batches.find((item) => item.episode_id === episode.id);
  const shotVersion = db.shot_versions.find((item) => item.shot_id === shot.id);
  if (!shotVersion) return;
  const video: VideoSegment = {
    id: newId("video"),
    generation_batch_id: batch?.id ?? newId("batch"),
    project_id: job.project_id ?? "project-snow",
    episode_id: episode.id,
    shot_id: shot.id,
    shot_version_id: shotVersion.id,
    segment_no: db.videos.filter((item) => item.episode_id === episode.id).length + 1,
    name: `${shot.title ?? `镜头 ${shot.shot_no}`} · 片段${db.videos.filter((item) => item.episode_id === episode.id).length + 1}`,
    provider_task_id: newId("provider-task"),
    media_object_id: null,
    duration_sec: null,
    aspect_ratio: "9:16",
    preview_url: null,
    thumbnail_url: null,
    status: "WAITING_PROVIDER",
    label_status: "PENDING",
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
  };
  db.videos.unshift(video);
};

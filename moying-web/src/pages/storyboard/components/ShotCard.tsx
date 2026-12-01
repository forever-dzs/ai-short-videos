import { Button, Tag } from "antd";
import type { Job } from "@/interface/job";
import type { ShotDetail } from "@/interface/shot";
import { ShotJobStatus } from "@/pages/storyboard/components/ShotJobStatus";
import { formatDuration } from "@/utils/format";

interface ShotCardProps {
  detail: ShotDetail;
  jobId?: string;
  assetJobIds?: Record<string, string>;
  onOpenAssets: () => void;
  onEditPrompt: () => void;
  onGenerateAssetImage: () => void;
  onGenerateVideo: () => void;
  onViewVideo: () => void;
  onReferenceAssets: () => void;
  videoGenerating?: boolean;
  onJobTerminal?: (job: Job) => void;
  onAssetJobTerminal?: (assetId: string, job: Job) => void;
}

const moderationText = {
  PENDING: "审核中",
  APPROVED: "审核通过",
  NEEDS_REVISION: "需修改",
  REJECTED: "审核拒绝",
};

export const ShotCard = ({
  detail,
  jobId,
  assetJobIds,
  onOpenAssets,
  onEditPrompt,
  onGenerateAssetImage,
  onGenerateVideo,
  onViewVideo,
  onReferenceAssets,
  videoGenerating,
  onJobTerminal,
  onAssetJobTerminal,
}: ShotCardProps) => {
  const { shot, version } = detail;
  const imageIndex = (shot.shot_no % 3) + 1;
  const reviewRejected = shot.review_status === "REJECTED";
  const reviewNeedsRevision = shot.review_status === "NEEDS_REVISION";
  const activeAssets = shot.assets.filter(
    (asset) => asset.reference_status === "ACTIVE",
  );
  const generatableAssets = shot.assets.filter(
    (asset) => asset.reference_status !== "ASSET_DELETED",
  );
  const pendingImageCount = shot.assets.filter(
    (asset) => asset.reference_status === "NO_IMAGE",
  ).length;
  const hasActualAssetImage = shot.assets.some(
    (asset) =>
      asset.reference_status === "ACTIVE" && Boolean(asset.thumbnail_url),
  );
  const hasVideo = shot.has_video || shot.video_count > 0;
  const unavailableAssetCount = shot.assets.filter(
    (asset) =>
      asset.reference_status === "ASSET_DELETED" ||
      asset.reference_status === "MEDIA_UNAVAILABLE",
  ).length;
  const allAssetsGenerating =
    generatableAssets.length > 0 &&
    generatableAssets.every((asset) => Boolean(assetJobIds?.[asset.asset_id]));
  const assetGenerationDisabled =
    reviewRejected || generatableAssets.length === 0 || allAssetsGenerating;
  const videoGenerationDisabled = reviewRejected || videoGenerating;
  return (
    <article className="shot-card">
      <div
        className="shot-thumb"
        style={{
          backgroundImage: `linear-gradient(180deg, rgba(5,10,20,.02), rgba(5,10,20,.66)), url(/assets/shot-${imageIndex}.jpg)`,
        }}
      >
        <span className="shot-index">SHOT {String(shot.shot_no).padStart(2, "0")}</span>
        <span className="shot-duration">{formatDuration(version.duration_sec)}</span>
        <div className="shot-thumb-caption">
          <span>{shot.shot_size ?? "景别未定"}</span>
          <span>{shot.camera_movement ?? "运镜未定"}</span>
        </div>
      </div>
      <div className="shot-body">
        <div className="shot-title-row">
          <h3>{shot.scene_description}</h3>
          <Tag
            color={
              reviewRejected ? "error" : reviewNeedsRevision ? "warning" : "success"
            }
          >
            {moderationText[shot.review_status]}
          </Tag>
        </div>
        {version.dialogue && <p className="shot-dialogue">{version.dialogue}</p>}
        <div className="shot-assets">
          {shot.assets.length > 0 ? (
            shot.assets.map((asset) => (
              <Tag
                key={asset.asset_version_id}
                color={
                  asset.reference_status !== "ACTIVE"
                    ? "default"
                    : asset.asset_type === "CHARACTER"
                      ? "blue"
                      : asset.asset_type === "SCENE"
                        ? "cyan"
                        : "gold"
                }
                className={
                  asset.reference_status === "ACTIVE"
                    ? undefined
                    : asset.reference_status === "NO_IMAGE"
                      ? "shot-asset-pending-image"
                      : "shot-asset-unavailable"
                }
              >
                {asset.asset_name}
                {asset.reference_status === "ASSET_DELETED"
                  ? " · 已删除"
                  : asset.reference_status === "NO_IMAGE"
                    ? " · 待生成图片"
                    : asset.reference_status === "MEDIA_UNAVAILABLE"
                      ? " · 图片不可用"
                      : ""}
              </Tag>
            ))
          ) : (
            <span className="muted-text">未关联资产，仅使用提示词生成</span>
          )}
        </div>
        <div className="shot-stats">
          <span>
            {activeAssets.length} 个可用资产引用
            {pendingImageCount > 0
              ? ` · ${pendingImageCount} 个待生成图片`
              : ""}
            {unavailableAssetCount > 0
              ? ` · ${unavailableAssetCount} 个失效`
              : ""}
          </span>
          <span>{shot.status}</span>
        </div>
        {jobId && (
          <ShotJobStatus
            jobId={jobId}
            label="视频生成"
            showMessages={false}
            onTerminal={onJobTerminal}
          />
        )}
        {Object.entries(assetJobIds ?? {}).map(([assetId, assetJobId]) => {
          const asset = shot.assets.find((item) => item.asset_id === assetId);
          return (
            <div className="asset-shot-job" key={assetId}>
              <span>{asset?.asset_name ?? "资产图"}</span>
              <ShotJobStatus
                jobId={assetJobId}
                onTerminal={(job) => onAssetJobTerminal?.(assetId, job)}
              />
            </div>
          );
        })}
        <div className="shot-actions">
          <Button
            type="text"
            size="small"
            disabled={!hasActualAssetImage}
            onClick={onOpenAssets}
          >
            查看资产
          </Button>
          <Button
            type="text"
            size="small"
            onClick={onGenerateAssetImage}
            disabled={assetGenerationDisabled}
          >
            生成资产
          </Button>
          <Button type="text" size="small" onClick={onReferenceAssets}>
            引用资产
          </Button>
          <Button
            type="text"
            size="small"
            onClick={onEditPrompt}
            disabled={Boolean(jobId)}
          >
            编辑提示词
          </Button>
          <Button
            type="text"
            size="small"
            disabled={!hasVideo}
            onClick={onViewVideo}
          >
            查看视频
          </Button>
          <Button
            type="text"
            size="small"
            onClick={onGenerateVideo}
            disabled={videoGenerationDisabled}
          >
            生成视频
          </Button>
        </div>
      </div>
    </article>
  );
};

import { PlayCircleFilled } from "@ant-design/icons";
import { Checkbox } from "antd";
import type { VideoLibraryItem } from "@/interface/video";
import { formatDuration } from "@/utils/format";

interface VideoCardProps {
  item: VideoLibraryItem;
  title: string;
  thumbnailUrl: string;
  aspectRatio: string;
  durationSec: number | null;
  selectionMode: boolean;
  selected: boolean;
  onToggle: () => void;
  onPlay: () => void;
}

export const VideoCard = ({
  item,
  title,
  thumbnailUrl,
  aspectRatio,
  durationSec,
  selectionMode,
  selected,
  onToggle,
  onPlay,
}: VideoCardProps) => (
  <article
    className={`video-card ${selected ? "is-selected" : ""}`}
    onClick={selectionMode ? onToggle : onPlay}
  >
    {selectionMode && (
      <span className="video-checkbox" onClick={(event) => event.stopPropagation()}>
        <Checkbox checked={selected} onChange={onToggle} aria-label={`选择 ${title}`} />
      </span>
    )}
    <div
      className="video-thumb"
      style={{
        backgroundImage: `linear-gradient(180deg, rgba(5,10,20,.02), rgba(5,10,20,.72)), url(${thumbnailUrl})`,
      }}
    >
      <span className="video-play">
        <PlayCircleFilled />
      </span>
      <span className="video-type">
        {item.resource_type === "SEGMENT" ? "视频片段" : "整集视频"}
      </span>
      <span className="video-ratio">{aspectRatio}</span>
    </div>
    <div className="video-card-body">
      <h3>{title}</h3>
      <div className="video-card-meta">
        <span className="video-duration">{formatDuration(durationSec)}</span>
        <span className="video-source">
          {item.resource_type === "SEGMENT" ? "按镜头生成" : "整集合成"}
        </span>
      </div>
    </div>
  </article>
);

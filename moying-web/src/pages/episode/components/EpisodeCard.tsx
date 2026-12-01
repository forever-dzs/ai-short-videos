import { ArrowRightOutlined, VideoCameraOutlined } from "@ant-design/icons";
import { Progress, Tag } from "antd";
import type { Episode } from "@/interface/episode";
import { formatDuration } from "@/utils/format";

interface EpisodeCardProps {
  episode: Episode;
  onOpen: () => void;
}

export const EpisodeCard = ({ episode, onOpen }: EpisodeCardProps) => (
  <article
    className="episode-card"
    onClick={onOpen}
  >
    <div className="episode-card-head">
      <span className="episode-number">EP {String(episode.episode_no).padStart(2, "0")}</span>
      <Tag color={episode.shot_total > 0 ? "green" : "default"}>
        {episode.shot_total > 0 ? "已拆分镜" : "待分镜"}
      </Tag>
      <ArrowRightOutlined className="episode-arrow" />
    </div>
    <h3>{episode.title}</h3>
    <div className="episode-meta-row">
      <span>目标 {formatDuration(episode.target_duration_sec)}</span>
      <span>{episode.shot_total} 镜</span>
    </div>
    <div className="episode-progress-row">
      <Progress
        percent={episode.progress ?? 0}
        showInfo={false}
        size="small"
        strokeColor={{ from: "#5b8cff", to: "#8e6bff" }}
      />
      <span>
        <VideoCameraOutlined /> 镜头视频 {episode.video_shot_completed}/
        {episode.video_shot_total}
      </span>
    </div>
    <div className="episode-foot">
      <span>{episode.current_version > 1 ? `用户版本 v${episode.current_version}` : "AI 初版"}</span>
      <span>{episode.progress !== null ? `${episode.progress}%` : "暂无进度"}</span>
    </div>
  </article>
);

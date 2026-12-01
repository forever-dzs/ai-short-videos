import {
  ArrowRightOutlined,
  FileTextOutlined,
  PictureOutlined,
  VideoCameraOutlined,
} from "@ant-design/icons";
import { Checkbox, Progress } from "antd";
import type { Project } from "@/interface/project";
import { formatDateTime, formatNumber } from "@/utils/format";

interface ProjectCardProps {
  project: Project;
  selectionMode: boolean;
  selected: boolean;
  onToggle: () => void;
  onOpen: () => void;
}

const coverByProject: Record<string, string> = {
  "project-snow": "/assets/project-snow.jpg",
  "project-harbor": "/assets/project-harbor.jpg",
  "project-mist": "/assets/project-mist.jpg",
};

export const ProjectCard = ({
  project,
  selectionMode,
  selected,
  onToggle,
  onOpen,
}: ProjectCardProps) => {
  const progress = project.progress;
  const storyboardProgress = project.episode_total
    ? `${formatNumber(project.storyboard_episode_completed)}/${formatNumber(project.episode_total)} 集`
    : "待分集";
  const videoShotProgress = project.video_shot_total
    ? `${formatNumber(project.video_shot_completed)}/${formatNumber(project.video_shot_total)}`
    : "待分镜";
  return (
    <article
      className={`project-card ${selected ? "is-selected" : ""}`}
      onClick={selectionMode ? onToggle : onOpen}
    >
      {selectionMode && (
        <div className="project-checkbox" onClick={(event) => event.stopPropagation()}>
          <Checkbox checked={selected} onChange={onToggle} aria-label={`选择 ${project.name}`} />
        </div>
      )}
      <div
        className="project-cover"
        style={{
          backgroundImage: `linear-gradient(180deg, rgba(7,14,28,.06), rgba(7,14,28,.68)), url(${coverByProject[project.id] ?? "/assets/project-snow.jpg"})`,
        }}
      >
        <span className="project-episode-badge">
          {project.episode_total} 集 · {project.shot_total} 分镜
        </span>
        <span className="project-cover-word">{project.name.slice(0, 1)}</span>
      </div>
      <div className="project-body">
        <div className="project-title-row">
          <h3>{project.name}</h3>
          <ArrowRightOutlined />
        </div>
        <div className="project-meta">
          <span>{project.novel_name ?? "尚未上传小说"}</span>
          <span>{project.novel_name ? "已关联小说" : "待解析"}</span>
        </div>
        <div className="project-progress-copy">
          <span>整体进度</span>
          <strong>{progress === null ? "暂无进度" : `${progress}%`}</strong>
        </div>
        <Progress
          percent={progress ?? 0}
          showInfo={false}
          size="small"
          strokeColor={{ from: "#5b8cff", to: "#8e6bff" }}
        />
        <div className="project-stage-stats">
          <span>
            <FileTextOutlined /> 分镜 {storyboardProgress}
          </span>
          <span>
            <VideoCameraOutlined /> 镜头视频 {videoShotProgress}
          </span>
        </div>
        <div className="project-stats">
          <span>{formatNumber(project.video_segment_total)} 段视频</span>
          <span>
            <PictureOutlined /> {formatNumber(project.asset_total)} 资产
          </span>
        </div>
        <div className="project-foot">
          <span>{formatDateTime(project.updated_at)} 更新</span>
        </div>
      </div>
    </article>
  );
};

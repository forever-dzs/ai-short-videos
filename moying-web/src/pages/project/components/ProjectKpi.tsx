import type { Project } from "@/interface/project";

export const ProjectKpi = ({ projects }: { projects: Project[] }) => {
  const totalEpisodes = projects.reduce((sum, item) => sum + item.episode_total, 0);
  const totalShots = projects.reduce((sum, item) => sum + item.shot_total, 0);
  const activeProjects = projects.filter((item) => item.status === "ACTIVE").length;
  return (
    <div className="kpi-grid">
      <div className="kpi-item">
        <span>项目总数</span>
        <strong>{projects.length}</strong>
        <small>{activeProjects} 个正在生产</small>
      </div>
      <div className="kpi-item">
        <span>剧集总数</span>
        <strong>{totalEpisodes}</strong>
        <small>统计来自服务端项目快照</small>
      </div>
      <div className="kpi-item">
        <span>分镜总数</span>
        <strong>{totalShots}</strong>
        <small>统计来自服务端项目快照</small>
      </div>
    </div>
  );
};

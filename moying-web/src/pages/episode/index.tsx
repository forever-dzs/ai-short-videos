import { ArrowLeftOutlined, HistoryOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Button, Space } from "antd";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { getScript } from "@/api/script";
import { getScriptEpisodes } from "@/api/episode";
import { getActiveJobs } from "@/api/job";
import { AsyncState, PageHeader } from "@/components/common";
import { ReplacementHistoryDrawer } from "@/components/replacement/ReplacementHistoryDrawer";
import { EpisodeCard } from "@/pages/episode/components/EpisodeCard";
import { episodeEntryPath } from "@/pages/project/flowNavigation";
import "@/pages/episode/episode.css";

const EpisodePage = () => {
  const { projectId, scriptId } = useParams();
  const navigate = useNavigate();
  const [historyOpen, setHistoryOpen] = useState(false);

  const scriptQuery = useQuery({
    queryKey: ["script", scriptId],
    queryFn: () => getScript(scriptId as string),
    enabled: Boolean(scriptId),
  });
  const episodesQuery = useQuery({
    queryKey: ["episodes", scriptId, { page: 1, page_size: 100 }],
    queryFn: () => getScriptEpisodes(scriptId as string, { page: 1, page_size: 100 }),
    enabled: Boolean(scriptId),
  });
  const activeJobsQuery = useQuery({
    queryKey: ["jobs", "active-workflow", { projectId }],
    queryFn: () => getActiveJobs({ project_id: projectId as string }),
    enabled: Boolean(projectId),
    refetchInterval: 5000,
  });
  const episodes = episodesQuery.data?.items ?? [];
  const activeStoryboardEpisodeIds = new Set(
    (activeJobsQuery.data ?? [])
      .filter((job) => job.job_type === "STORYBOARD_SPLIT")
      .map((job) => String(job.input_summary.episode_id ?? "")),
  );

  return (
    <div className="page-wrap">
      <PageHeader
        title="剧集"
        description={`${scriptQuery.data?.title ?? "剧本"} · 分集结果来自服务端，进度与视频统计不做前端拼接。`}
        extra={
          <Space>
            <Button
              icon={<HistoryOutlined />}
              disabled={!projectId || !scriptId}
              onClick={() => setHistoryOpen(true)}
            >
              历史版本
            </Button>
            <Button
              icon={<ArrowLeftOutlined />}
              onClick={() => navigate(`/projects/${projectId}/scripts/${scriptId}`)}
            >
              返回剧本
            </Button>
          </Space>
        }
      />
      <AsyncState
        loading={episodesQuery.isLoading || activeJobsQuery.isLoading}
        error={episodesQuery.error ?? activeJobsQuery.error}
        empty={episodes.length === 0}
        emptyText="还没有剧集，回到剧本页执行“保存并分集”"
        onRetry={() => void episodesQuery.refetch()}
      >
        <div className="episode-summary">
          <div>
            <span>剧集总数</span>
            <strong>{episodes.length}</strong>
          </div>
          <div>
            <span>已拆镜</span>
            <strong>{episodes.filter((item) => item.shot_total > 0).length}</strong>
          </div>
          <div>
            <span>视频片段</span>
            <strong>
              {episodes.reduce((sum, item) => sum + item.video_segment_total, 0)}
            </strong>
          </div>
        </div>
        <div className="episode-grid">
          {episodes.map((episode) => (
            <EpisodeCard
              key={episode.id}
              episode={episode}
              onOpen={() =>
                navigate(
                  episodeEntryPath(
                    episode,
                    activeStoryboardEpisodeIds.has(episode.id),
                  ),
                )
              }
            />
          ))}
        </div>
      </AsyncState>
      <ReplacementHistoryDrawer
        projectId={projectId as string}
        scriptId={scriptId}
        hasActiveJobs={Boolean(activeJobsQuery.data?.length)}
        activeJobsLoading={activeJobsQuery.isLoading}
        open={historyOpen && Boolean(projectId)}
        onClose={() => setHistoryOpen(false)}
        onRestored={() => {
          void episodesQuery.refetch();
          setHistoryOpen(false);
        }}
      />
    </div>
  );
};

export default EpisodePage;

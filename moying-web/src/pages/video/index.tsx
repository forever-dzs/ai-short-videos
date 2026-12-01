import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { App, Pagination, Select } from "antd";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { getProjects } from "@/api/project";
import { batchDeleteResources as batchDelete } from "@/api/resource";
import { getProjectScripts } from "@/api/script";
import { getScriptEpisodes } from "@/api/episode";
import {
  composeVideoBatch,
  getVideoLibrary,
} from "@/api/video";
import { BatchDeleteResultModal, BatchToolbar } from "@/components/batch";
import { AsyncState, PageHeader } from "@/components/common";
import { VideoPlayerDialog, type PlayableVideo } from "@/components/media";
import { useSelection } from "@/hooks/common/useSelection";
import type { BatchDeleteResult } from "@/interface/common";
import type { Episode } from "@/interface/episode";
import type { VideoLibraryItem } from "@/interface/video";
import { ComposeVideoDialog } from "@/pages/video/components/ComposeVideoDialog";
import { VideoHierarchy } from "@/pages/video/components/VideoHierarchy";
import { getErrorMessage } from "@/utils/errorCode";
import "@/pages/video/video.css";

const ALL_PROJECTS = "__all_projects__";
const ALL_SCRIPTS = "__all_scripts__";

const titleFor = (
  item: VideoLibraryItem,
  episodes: Array<{ id: string; title: string }>,
): string => {
  if (item.data.name) return item.data.name;
  const episode = episodes.find((entry) => entry.id === item.data.episode_id);
  if (item.resource_type === "SEGMENT") {
    return `${episode?.title ?? "剧集"} · 片段 ${String(item.data.segment_no).padStart(2, "0")}`;
  }
  return `${episode?.title ?? "剧集"} · 整集视频`;
};

const aspectFor = (item: VideoLibraryItem): string => item.data.aspect_ratio;

const thumbFor = (item: VideoLibraryItem): string => {
  if (item.data.thumbnail_url) return item.data.thumbnail_url;
  const index =
    item.resource_type === "SEGMENT" ? item.data.segment_no % 3 : 1;
  return `/assets/shot-${index + 1}.jpg`;
};

const toPlayableVideo = (
  item: VideoLibraryItem,
  title: string,
): PlayableVideo => {
  const data = item.data;
  return {
    title,
    url: data.preview_url,
    thumbnail_url: data.thumbnail_url,
    duration_sec: data.duration_sec,
    aspect_ratio: data.aspect_ratio,
    label_status: data.label_status,
  };
};

const VideoPage = () => {
  const { message, modal } = App.useApp();
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();
  const routeProjectId = searchParams.get("project_id") ?? undefined;
  const routeScriptId = searchParams.get("script_id") ?? undefined;
  const routeEpisodeId = searchParams.get("episode_id") ?? undefined;
  const routeShotId = searchParams.get("shot_id") ?? undefined;
  const [projectId, setProjectId] = useState<string>(
    routeProjectId ?? ALL_PROJECTS,
  );
  const [scriptId, setScriptId] = useState<string | undefined>(routeScriptId);
  const [episodeId, setEpisodeId] = useState<string | undefined>(routeEpisodeId);
  const [shotId, setShotId] = useState<string | undefined>(routeShotId);
  const [page, setPage] = useState(1);
  const [playing, setPlaying] = useState<PlayableVideo | null>(null);
  const [deleteResult, setDeleteResult] = useState<BatchDeleteResult | null>(null);
  const [composeTarget, setComposeTarget] = useState<{
    episode: Episode;
    items: VideoLibraryItem[];
  } | null>(null);
  const selection = useSelection("VIDEO_LIBRARY");

  const projectsQuery = useQuery({
    queryKey: ["projects", { page: 1, page_size: 100 }],
    queryFn: () => getProjects({ page: 1, page_size: 100 }),
  });
  useEffect(() => {
    setProjectId(routeProjectId ?? ALL_PROJECTS);
    setScriptId(routeScriptId);
    setEpisodeId(routeEpisodeId);
    setShotId(routeShotId);
    setPage(1);
  }, [routeEpisodeId, routeProjectId, routeScriptId, routeShotId]);
  const scriptsQuery = useQuery({
    queryKey: ["scripts", projectId],
    queryFn: async () => {
      const projectIds =
        projectId === ALL_PROJECTS
          ? (projectsQuery.data?.items.map((project) => project.id) ?? [])
          : [projectId];
      const collections = await Promise.all(
        projectIds.map((id) => getProjectScripts(id)),
      );
      return collections.flat();
    },
    enabled:
      Boolean(projectId) &&
      (projectId !== ALL_PROJECTS || Boolean(projectsQuery.data)),
  });
  const episodesQuery = useQuery({
    queryKey: ["videos", "episodes", projectId],
    queryFn: async () => {
      const scripts = scriptsQuery.data ?? [];
      const pages = await Promise.all(
        scripts.map((script) =>
          getScriptEpisodes(script.id, { page: 1, page_size: 100 }),
        ),
      );
      return pages.flatMap((page) => page.items);
    },
    enabled: Boolean(scriptsQuery.data?.length),
  });
  const pageSize = 50;
  const videosQuery = useQuery({
    queryKey: [
      "videos",
      projectId,
      {
        script_id: scriptId,
        episode_id: episodeId,
        shot_id: shotId,
        page,
        page_size: pageSize,
      },
    ],
    queryFn: () =>
      getVideoLibrary({
        project_id: projectId === ALL_PROJECTS ? undefined : projectId,
        script_id: scriptId,
        episode_id: episodeId,
        shot_id: shotId,
        page,
        page_size: pageSize,
      }),
    enabled:
      Boolean(projectId) &&
      (projectId !== ALL_PROJECTS || Boolean(projectsQuery.data)),
  });
  const scripts = useMemo(() => scriptsQuery.data ?? [], [scriptsQuery.data]);
  const episodes = useMemo(() => episodesQuery.data ?? [], [episodesQuery.data]);
  const videos = useMemo(() => videosQuery.data?.items ?? [], [videosQuery.data?.items]);
  const grouped = useMemo(
    () =>
      scripts
        .map((script) => ({
          script,
          episodes: episodes
            .filter((episode) => episode.script_id === script.id)
            .map((episode) => ({
              episode,
              videos: videos.filter((item) => item.data.episode_id === episode.id),
            }))
            .filter((group) => group.videos.length > 0),
        }))
        .filter((group) => group.episodes.length > 0),
    [episodes, scripts, videos],
  );

  const batchMutation = useMutation({
    mutationFn: () =>
      batchDelete({
        items: selection.selectedIds.map((resource_id) => {
          const target = videos.find((item) => item.data.id === resource_id);
          return {
            resource_type:
              target?.resource_type === "EPISODE_VIDEO"
                ? "EPISODE_VIDEO"
                : "VIDEO_SEGMENT",
            resource_id,
          };
        }),
      }),
    onSuccess: (result) => {
      setDeleteResult(result);
      selection.exit();
      void queryClient.invalidateQueries({ queryKey: ["videos"] });
    },
  });

  const composeMutation = useMutation({
    mutationFn: ({
      batchId,
      segmentIds,
    }: {
      batchId: string;
      segmentIds: string[];
    }) =>
      composeVideoBatch(batchId, {
        segment_ids: segmentIds,
        audio_media_object_id: null,
        resolution: "1080x1920",
        frame_rate: 30,
        audio_strategy: null,
        subtitle_enabled: false,
        subtitle_media_object_id: null,
      }),
    onSuccess: () => {
      message.success("视频合成任务已受理");
      setComposeTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["videos"] });
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    },
  });

  const requestDelete = () => {
    modal.confirm({
      title: `批量删除 ${selection.count} 个视频？`,
      content: "视频使用软删除；存在运行中任务时由服务端返回待处理状态。",
      okText: "确认删除",
      okButtonProps: { danger: true },
      onOk: () => batchMutation.mutateAsync(),
    });
  };

  const openComposeDialog = (
    episode: Episode,
    items: VideoLibraryItem[],
  ) => {
    selection.exit();
    setComposeTarget({ episode, items });
  };

  return (
    <div className="page-wrap">
      <PageHeader
        title="视频库"
        description="按剧本和剧集组织视频片段与整集视频；两类实体分别展示。"
        extra={
          <BatchToolbar
            active={selection.active}
            count={selection.count}
            loading={batchMutation.isPending}
            onEnter={selection.enter}
            onExit={selection.exit}
            onDelete={requestDelete}
          />
        }
      />
      <div className="filter-bar">
        <Select
          value={projectId}
          placeholder="选择项目"
          style={{ width: 210 }}
          loading={projectsQuery.isLoading}
          options={[
            { value: ALL_PROJECTS, label: "全部项目" },
            ...(projectsQuery.data?.items.map((project) => ({
              value: project.id,
              label: project.name,
            })) ?? []),
          ]}
          onChange={(value) => {
            setProjectId(value);
            setScriptId(undefined);
            setEpisodeId(undefined);
            setShotId(undefined);
            setPage(1);
            selection.exit();
          }}
        />
        <Select
          allowClear
          value={scriptId ?? ALL_SCRIPTS}
          placeholder="全部剧本"
          style={{ width: 240 }}
          options={[
            { value: ALL_SCRIPTS, label: "全部剧本" },
            ...scripts.map((script) => ({
              value: script.id,
              label: script.title,
            })),
          ]}
          onChange={(value) => {
            setScriptId(value === ALL_SCRIPTS ? undefined : value);
            setEpisodeId(undefined);
            setShotId(undefined);
            setPage(1);
            selection.exit();
          }}
        />
        <span className="filter-count">共 {videosQuery.data?.total ?? 0} 个视频</span>
      </div>
      <AsyncState
        loading={
          projectsQuery.isLoading ||
          videosQuery.isLoading ||
          scriptsQuery.isLoading ||
          episodesQuery.isLoading
        }
        error={
          projectsQuery.error ??
          videosQuery.error ??
          scriptsQuery.error ??
          episodesQuery.error
        }
        empty={videos.length === 0}
        emptyText="当前项目中还没有视频片段"
        onRetry={() => {
          void videosQuery.refetch();
          void scriptsQuery.refetch();
          void episodesQuery.refetch();
          void projectsQuery.refetch();
        }}
      >
        <VideoHierarchy
          groups={grouped}
          selectionMode={selection.active}
          selectedIds={selection.selectedSet}
          titleFor={(item) => titleFor(item, episodes)}
          aspectFor={aspectFor}
          thumbnailFor={thumbFor}
          onToggle={selection.toggle}
          onToggleGroup={selection.toggleGroup}
          onPlay={(item) =>
            setPlaying(toPlayableVideo(item, titleFor(item, episodes)))
          }
          onCompose={openComposeDialog}
        />
      </AsyncState>
      {(videosQuery.data?.total ?? 0) > pageSize && (
        <Pagination
          className="library-pagination"
          current={page}
          pageSize={pageSize}
          total={videosQuery.data?.total ?? 0}
          showSizeChanger={false}
          showTotal={(total) => `共 ${total} 个视频`}
          onChange={(nextPage) => {
            setPage(nextPage);
            selection.exit();
          }}
        />
      )}
      <VideoPlayerDialog
        video={playing}
        open={Boolean(playing)}
        onClose={() => setPlaying(null)}
      />
      {composeTarget && (
        <ComposeVideoDialog
          episode={composeTarget.episode}
          items={composeTarget.items}
          open
          loading={composeMutation.isPending}
          thumbnailFor={thumbFor}
          onClose={() => {
            if (!composeMutation.isPending) setComposeTarget(null);
          }}
          onConfirm={(batchId, segmentIds) =>
            composeMutation.mutate({ batchId, segmentIds })
          }
        />
      )}
      <BatchDeleteResultModal
        result={deleteResult}
        open={Boolean(deleteResult)}
        onClose={() => setDeleteResult(null)}
      />
      {batchMutation.error && (
        <div className="inline-error">{getErrorMessage(batchMutation.error)}</div>
      )}
    </div>
  );
};

export default VideoPage;

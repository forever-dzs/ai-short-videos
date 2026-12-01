import {
  ArrowLeftOutlined,
  ReloadOutlined,
} from "@ant-design/icons";
import {
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { Alert, App, Button, Space, Tag } from "antd";
import { useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { generateAssetImage } from "@/api/asset";
import {
  generateEpisodeVideo,
  getEpisode,
  getEpisodeVersions,
} from "@/api/episode";
import { getModelConfigs } from "@/api/modelConfig";
import { getScript } from "@/api/script";
import { getEpisodeShots, getShot, updateShotPrompt } from "@/api/shot";
import { AsyncState, PageHeader } from "@/components/common";
import { JobProgress } from "@/components/job";
import {
  getWorkflowJobFeedback,
  useActiveWorkflowJobs,
  useJobWatcher,
} from "@/hooks/job";
import type { AssetGenerationItem } from "@/interface/asset";
import type { JobStatus } from "@/interface/enums";
import type { Job } from "@/interface/job";
import type { ShotDetail } from "@/interface/shot";
import { AssetGenDialog } from "@/pages/storyboard/components/AssetGenDialog";
import { PromptDialog } from "@/pages/storyboard/components/PromptDialog";
import { ShotCard } from "@/pages/storyboard/components/ShotCard";
import { VideoGenerateDialog } from "@/pages/storyboard/components/VideoGenerateDialog";
import {
  activeVideoJobIdsByShot,
  shouldConfirmVideoSplit,
  videoSplitLimitText,
} from "@/pages/storyboard/videoGeneration";
import { useAppStore } from "@/stores/appStore";
import { getErrorMessage } from "@/utils/errorCode";
import { formatDuration } from "@/utils/format";
import { removeKey } from "@/utils/storage";
import "@/pages/storyboard/storyboard.css";

const activeStatuses: JobStatus[] = [
  "PENDING",
  "QUEUED",
  "RUNNING",
  "WAITING_PROVIDER",
  "WAITING_REVIEW",
  "CANCELLING",
];

const imageJobTypes = new Set(["IMAGE_GENERATION", "GENERATE_ASSET_IMAGE"]);

const StoryboardPage = () => {
  const { episodeId } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { message, modal } = App.useApp();
  const [selectedShotId, setSelectedShotId] = useState<string | null>(null);
  const [dialog, setDialog] = useState<"prompt" | "asset" | "video" | null>(
    null,
  );
  const [acceptedVideoJobId, setAcceptedVideoJobId] = useState<string | null>(
    null,
  );
  const [acceptedVideoShotId, setAcceptedVideoShotId] = useState<string | null>(
    null,
  );
  const handledVideoJobRef = useRef<string | null>(null);
  const [acceptedAssetJobs, setAcceptedAssetJobs] = useState<
    Record<string, Record<string, string>>
  >({});

  const episodeQuery = useQuery({
    queryKey: ["episode", episodeId],
    queryFn: () => getEpisode(episodeId as string),
    enabled: Boolean(episodeId),
  });
  const scriptQuery = useQuery({
    queryKey: ["script", episodeQuery.data?.script_id],
    queryFn: () => getScript(episodeQuery.data?.script_id as string),
    enabled: Boolean(episodeQuery.data?.script_id),
  });
  const shotsQuery = useQuery({
    queryKey: ["shots", episodeId, { page: 1, page_size: 100 }],
    queryFn: () => getEpisodeShots(episodeId as string, { page: 1, page_size: 100 }),
    enabled: Boolean(episodeId),
    refetchOnMount: "always",
  });
  const shotDetails = useQueries({
    queries: (shotsQuery.isFetching ? [] : shotsQuery.data?.items ?? []).map((shot) => ({
      queryKey: ["shot", shot.id],
      queryFn: () => getShot(shot.id),
      enabled: Boolean(shot.id),
    })),
  });
  const jobsQuery = useActiveWorkflowJobs({ episodeId });
  const imageModelsQuery = useQuery({
    queryKey: ["model-configs", "IMAGE", "storyboard"],
    queryFn: () =>
      getModelConfigs({
        model_type: "IMAGE",
        include_internal: import.meta.env.VITE_USE_MOCK === "true",
        page: 1,
        page_size: 100,
      }),
    staleTime: 60_000,
  });
  const videoModelsQuery = useQuery({
    queryKey: ["model-configs", "VIDEO", "storyboard"],
    queryFn: () =>
      getModelConfigs({
        model_type: "VIDEO",
        include_internal: import.meta.env.VITE_USE_MOCK === "true",
        page: 1,
        page_size: 100,
      }),
    staleTime: 60_000,
  });
  const episodeVersionsQuery = useQuery({
    queryKey: ["episode-versions", episodeId],
    queryFn: () => getEpisodeVersions(episodeId as string),
    enabled: Boolean(episodeId),
    staleTime: 60_000,
  });

  const details = shotDetails
    .map((query) => query.data)
    .filter((item): item is ShotDetail => Boolean(item));
  const selectedDetail =
    details.find((item) => item.shot.id === selectedShotId) ?? null;
  const imageModels = (imageModelsQuery.data?.items ?? []).filter(
    (model) => model.enabled,
  );
  const defaultImageModel =
    imageModels.find((model) => model.is_default) ?? imageModels[0] ?? null;
  const videoModels = (videoModelsQuery.data?.items ?? []).filter(
    (model) => model.enabled && model.last_test_status === "SUCCEEDED",
  );
  const enabledVideoModel =
    videoModels.find((model) => model.is_default) ?? videoModels[0] ?? null;
  const currentEpisodeVersion =
    episodeVersionsQuery.data?.find(
      (version) => version.version === episodeQuery.data?.current_version,
    ) ?? null;

  const activeSplitJob = useMemo(
    () =>
      jobsQuery.jobs.find(
        (job) =>
          job.job_type === "STORYBOARD_SPLIT" &&
          job.input_summary.episode_id === episodeId &&
          activeStatuses.includes(job.status),
      ) ?? null,
    [episodeId, jobsQuery.jobs],
  );
  const splitJobQuery = useJobWatcher(activeSplitJob?.id ?? null, {
    onTerminal: (job) => {
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
      const feedback = getWorkflowJobFeedback(job, {
        success: "分镜生成完成",
        failure: "分镜生成失败",
        cancelled: "分镜生成任务已取消",
      });
      message[feedback.type](feedback.content);
      if (job.status === "SUCCEEDED") {
        void shotsQuery.refetch();
      }
    },
  });
  const videoJobsByShot = useMemo(() => {
    const map = activeVideoJobIdsByShot(
      jobsQuery.jobs,
      episodeId,
      activeStatuses,
    );
    if (acceptedVideoJobId && acceptedVideoShotId) {
      map[acceptedVideoShotId] = acceptedVideoJobId;
    }
    return map;
  }, [
    acceptedVideoJobId,
    acceptedVideoShotId,
    episodeId,
    jobsQuery.jobs,
  ]);
  const assetJobsByShot = useMemo(() => {
    const map: Record<string, Record<string, string>> = {};
    const jobsByAsset = new Map<string, string>();
    const directShotJobs = new Map<string, string>();
    jobsQuery.jobs.forEach((job) => {
      const assetId = job.input_summary.asset_id;
      const jobShotId = job.input_summary.shot_id;
      if (
        typeof assetId === "string" &&
        imageJobTypes.has(job.job_type) &&
        activeStatuses.includes(job.status) &&
        !jobsByAsset.has(assetId)
      ) {
        jobsByAsset.set(assetId, job.id);
      } else if (
        typeof jobShotId === "string" &&
        imageJobTypes.has(job.job_type) &&
        activeStatuses.includes(job.status) &&
        !directShotJobs.has(jobShotId)
      ) {
        directShotJobs.set(jobShotId, job.id);
      }
    });
    details.forEach((detail) => {
      const shotJobs: Record<string, string> = {};
      detail.shot.assets.forEach((asset) => {
        if (asset.reference_status !== "ACTIVE") return;
        const jobId = jobsByAsset.get(asset.asset_id) ?? directShotJobs.get(detail.shot.id);
        if (jobId) shotJobs[asset.asset_id] = jobId;
      });
      const accepted = acceptedAssetJobs[detail.shot.id];
      if (Object.keys(shotJobs).length > 0) map[detail.shot.id] = shotJobs;
      else if (accepted && Object.keys(accepted).length > 0) map[detail.shot.id] = accepted;
    });
    return map;
  }, [acceptedAssetJobs, details, jobsQuery.jobs]);

  const preferences = useAppStore((state) => state.generation_preferences);

  const promptMutation = useMutation({
    mutationFn: async (input: {
      prompt: string;
      useDefault: boolean;
      referenceAssetVersionIds: string[];
    }) => {
      if (!selectedDetail) throw new Error("镜头不存在");
      const { shot, version } = selectedDetail;
      return updateShotPrompt(shot.id, {
        video_prompt: input.prompt,
        base_version: version.version,
        use_default: input.useDefault,
        reference_asset_version_ids: input.referenceAssetVersionIds,
      });
    },
    onSuccess: (result) => {
      removeKey(`moying:draft:shot-prompt:${result.shot.id}:${result.version.version - 1}`);
      setDialog(null);
      message.success("镜头提示词已保存");
      void queryClient.invalidateQueries({ queryKey: ["shot", result.shot.id] });
      void queryClient.invalidateQueries({ queryKey: ["shots", episodeId] });
    },
    onError: (error) => message.error(error instanceof Error ? error.message : "保存失败"),
  });

  const assetMutation = useMutation({
    mutationFn: async (input: {
      shotId: string;
      items: AssetGenerationItem[];
    }) => {
      const results = await Promise.allSettled(
        input.items.map(async (item) => ({
          item,
          result: await generateAssetImage(item.asset_id, {
            model_config_id: defaultImageModel?.id ?? null,
            prompt: item.prompt.trim(),
            force_new_version: false,
          }),
        })),
      );
      return { shotId: input.shotId, items: input.items, results };
    },
    onSuccess: ({ shotId, results }) => {
      const jobs: Record<string, string> = {};
      let succeeded = 0;
      let failed = 0;
      results.forEach((result) => {
        if (result.status === "fulfilled") {
          succeeded += 1;
          jobs[result.value.item.asset_id] = result.value.result.job_id;
        } else {
          failed += 1;
        }
      });
      if (succeeded > 0) {
        setAcceptedAssetJobs((current) => ({
          ...current,
          [shotId]: { ...(current[shotId] ?? {}), ...jobs },
        }));
        setDialog(null);
        message.success(`已创建 ${succeeded} 个资产图生成任务`);
      }
      if (failed > 0) message.error(`${failed} 个资产图任务创建失败`);
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
      void queryClient.invalidateQueries({ queryKey: ["assets"] });
      void queryClient.invalidateQueries({ queryKey: ["asset-versions"] });
      void queryClient.invalidateQueries({ queryKey: ["shot", shotId] });
    },
    onError: (error) =>
      message.error(error instanceof Error ? error.message : "创建资产图任务失败"),
  });
  const videoMutation = useMutation({
    mutationFn: async (input: {
      modelConfigId: string;
      aspectRatio: "9:16" | "16:9" | "1:1";
      allowSplit: boolean;
    }) => {
      if (!episodeId || !selectedDetail) {
        throw new Error("镜头或剧集信息不存在");
      }
      if (!currentEpisodeVersion) {
        throw new Error("未找到当前剧集版本，请刷新后重试");
      }
      return generateEpisodeVideo(episodeId, {
        episode_version_id: currentEpisodeVersion.id,
        model_config_id: input.modelConfigId,
        shot_ids: [selectedDetail.shot.id],
        allow_split: input.allowSplit,
        aspect_ratio: input.aspectRatio,
        generation_strategy: null,
        prompt_override: null,
        force_new_batch: false,
      });
    },
    onSuccess: (job) => {
      handledVideoJobRef.current = null;
      setAcceptedVideoJobId(job.job_id);
      setAcceptedVideoShotId(selectedDetail?.shot.id ?? null);
      setDialog(null);
      message.success("视频生成任务已受理");
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
      void queryClient.invalidateQueries({ queryKey: ["videos"] });
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });

  const openPromptDialog = async (shotId: string) => {
    try {
      await queryClient.fetchQuery({
        queryKey: ["shot", shotId],
        queryFn: () => getShot(shotId),
        staleTime: 0,
      });
      setSelectedShotId(shotId);
      setDialog("prompt");
    } catch (error) {
      message.error(error instanceof Error ? error.message : "读取镜头详情失败");
    }
  };

  const openAssetDialog = (shotId: string) => {
    setSelectedShotId(shotId);
    setDialog("asset");
  };

  const openVideoDialog = (shotId: string) => {
    if (!currentEpisodeVersion) {
      message.warning("当前剧集版本尚未就绪，请刷新后重试");
      return;
    }
    setSelectedShotId(shotId);
    setDialog("video");
  };

  const clearAssetJob = (shotId: string, assetId: string, jobId: string) => {
    setAcceptedAssetJobs((current) => {
      const shotJobs = { ...(current[shotId] ?? {}) };
      if (shotJobs[assetId] !== jobId) return current;
      delete shotJobs[assetId];
      const next = { ...current };
      if (Object.keys(shotJobs).length > 0) next[shotId] = shotJobs;
      else delete next[shotId];
      return next;
    });
    void queryClient.invalidateQueries({ queryKey: ["jobs"] });
    void queryClient.invalidateQueries({ queryKey: ["assets"] });
    void queryClient.invalidateQueries({ queryKey: ["asset-versions"] });
    void queryClient.invalidateQueries({ queryKey: ["shot", shotId] });
  };

  const handleVideoJobTerminal = (job: Job) => {
    if (handledVideoJobRef.current === job.id) return;
    handledVideoJobRef.current = job.id;
    setAcceptedVideoJobId(null);
    setAcceptedVideoShotId(null);
    void queryClient.invalidateQueries({ queryKey: ["jobs"] });
    void queryClient.invalidateQueries({ queryKey: ["videos"] });
    void queryClient.invalidateQueries({ queryKey: ["episodes"] });
    void queryClient.invalidateQueries({ queryKey: ["episode"] });
    const feedback = getWorkflowJobFeedback(job, {
      success: "单镜头视频生成完成",
      failure: "视频片段生成失败",
      cancelled: "视频生成任务已取消",
    });
    message[feedback.type](feedback.content);
  };

  const loading =
    shotsQuery.isLoading ||
    shotsQuery.isFetching ||
    shotDetails.some((query) => query.isLoading) ||
    jobsQuery.query.isLoading;
  const error = shotsQuery.error ?? shotDetails.find((query) => query.error)?.error;

  return (
    <div className="page-wrap storyboard-page">
      <PageHeader
        title={episodeQuery.data ? `分镜 · ${episodeQuery.data.title}` : "分镜"}
        description="镜头提示词与资产引用锁定服务端版本；资产图按项目级资产生成。"
        extra={
          <Space>
            <Button
              icon={<ArrowLeftOutlined />}
              onClick={() => navigate(`/episodes/${episodeId}`)}
            >
              返回单集
            </Button>
            <Button
              icon={<ReloadOutlined />}
              onClick={() => {
                void shotsQuery.refetch();
                shotDetails.forEach((query) => void query.refetch());
              }}
            >
              刷新分镜
            </Button>
          </Space>
        }
      />
      {episodeQuery.data && (
        <div className="storyboard-summary">
          <div>
            <span>镜头数量</span>
            <strong>{shotsQuery.data?.total ?? 0}</strong>
          </div>
          <div>
            <span>整集目标时长</span>
            <strong>{formatDuration(episodeQuery.data.target_duration_sec)}</strong>
          </div>
          <div>
            <span>单镜头参考</span>
            <strong>{formatDuration(preferences.default_shot_duration_sec)}</strong>
          </div>
          <div>
            <span>时长策略</span>
            <Tag color="blue">
              {preferences.duration_strategy === "AI_ADAPTIVE"
                ? "AI 自适应"
                : "固定参考"}
            </Tag>
          </div>
        </div>
      )}
      {preferences.duration_strategy === "AI_ADAPTIVE" && (
        <Alert
          className="storyboard-strategy-alert"
          type="info"
          showIcon
          message="实际镜头时长由 AI 按剧情节奏分配，参考时长不保证镜头数量。"
        />
      )}
      {splitJobQuery.data && (
        <div className="job-inline-card">
          <JobProgress job={splitJobQuery.data} />
        </div>
      )}
      <AsyncState
        loading={loading}
        error={error}
        empty={(shotsQuery.data?.total ?? 0) === 0 && !activeSplitJob}
        emptyText={
          activeSplitJob
            ? "分镜生成中，完成后会自动刷新"
            : "尚未拆分镜头，请返回单集页执行“保存并分镜”"
        }
        onRetry={() => {
          void shotsQuery.refetch();
          shotDetails.forEach((query) => void query.refetch());
        }}
      >
        <div className="storyboard-grid">
          {details.map((detail) => {
            const shotId = detail.shot.id;
            const assetJobIds = assetJobsByShot[shotId] ?? {};
            return (
              <ShotCard
                key={shotId}
                detail={detail}
                jobId={videoJobsByShot[shotId]}
                onJobTerminal={handleVideoJobTerminal}
                assetJobIds={assetJobIds}
                onOpenAssets={() =>
                  navigate(
                    `/assets?shot_id=${shotId}&script_id=${episodeQuery.data?.script_id ?? ""}`,
                  )
                }
                onEditPrompt={() => void openPromptDialog(shotId)}
                onGenerateAssetImage={() => openAssetDialog(shotId)}
                onGenerateVideo={() => openVideoDialog(shotId)}
                onViewVideo={() => {
                  const projectId = scriptQuery.data?.project_id;
                  if (!projectId) {
                    message.warning("项目信息尚未加载完成");
                    return;
                  }
                  navigate(
                    `/videos?${new URLSearchParams({
                      project_id: projectId,
                      script_id: episodeQuery.data?.script_id ?? "",
                      episode_id: episodeId ?? "",
                      shot_id: shotId,
                    }).toString()}`,
                  );
                }}
                videoGenerating={
                  Boolean(videoJobsByShot[shotId]) || videoMutation.isPending
                }
                onReferenceAssets={() =>
                  navigate(
                    `/assets?${new URLSearchParams({
                      mode: "reference",
                      shot_id: shotId,
                      script_id: episodeQuery.data?.script_id ?? "",
                      return_to: `/episodes/${episodeId}/storyboard`,
                    }).toString()}`,
                  )
                }
                onAssetJobTerminal={(assetId, job) =>
                  clearAssetJob(shotId, assetId, job.id)
                }
              />
            );
          })}
        </div>
      </AsyncState>
      <PromptDialog
        detail={selectedDetail}
        open={dialog === "prompt"}
        loading={promptMutation.isPending}
        onClose={() => setDialog(null)}
        onSubmit={(prompt, useDefault, referenceAssetVersionIds) =>
          promptMutation.mutate({ prompt, useDefault, referenceAssetVersionIds })
        }
      />
      <AssetGenDialog
        detail={selectedDetail}
        open={dialog === "asset"}
        loading={assetMutation.isPending}
        hasImageModel={!imageModelsQuery.isLoading && imageModels.length > 0}
        assetJobIds={assetJobsByShot[selectedShotId ?? ""] ?? {}}
        onClose={() => setDialog(null)}
        onSubmit={(items) => {
          if (!selectedDetail) return;
          assetMutation.mutate({
            shotId: selectedDetail.shot.id,
            items,
          });
        }}
      />
      <VideoGenerateDialog
        detail={selectedDetail}
        open={dialog === "video"}
        loading={videoMutation.isPending}
        defaultAspectRatio={preferences.aspect_ratio}
        hasVideoModel={Boolean(enabledVideoModel)}
        modelName={enabledVideoModel?.model_name ?? null}
        onClose={() => setDialog(null)}
        onSubmit={(aspectRatio) => {
          if (!enabledVideoModel) {
            message.warning("请先在设置中启用视频模型");
            return;
          }
          const duration = selectedDetail?.version.duration_sec ?? 0;
          if (shouldConfirmVideoSplit(enabledVideoModel, duration)) {
            modal.confirm({
              title: "镜头时长超过模型限制",
              content: `${videoSplitLimitText(enabledVideoModel)}，是否允许自动拆分？`,
              okText: "允许拆分",
              cancelText: "取消",
              onOk: () =>
                videoMutation.mutate({
                  modelConfigId: enabledVideoModel.id,
                  aspectRatio,
                  allowSplit: true,
                }),
            });
            return;
          }
          videoMutation.mutate({
            modelConfigId: enabledVideoModel.id,
            aspectRatio,
            allowSplit: false,
          });
        }}
      />
    </div>
  );
};

export default StoryboardPage;

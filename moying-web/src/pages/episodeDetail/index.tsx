import { App, Alert, Button, Space, Tag } from "antd";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  getEpisode,
  getEpisodeVersions,
  saveEpisode,
  splitEpisodeShots,
} from "@/api/episode";
import { getScript } from "@/api/script";
import { getActiveJobs } from "@/api/job";
import { AsyncState, PageHeader, VersionConflictModal, type VersionConflictState } from "@/components/common";
import { JobProgress } from "@/components/job";
import { useParamLock } from "@/hooks/common/useParamLock";
import {
  invalidateActiveWorkflowJobs,
  useActiveWorkflowJobs,
  useJobWatcher,
} from "@/hooks/job";
import type { DurationStrategy } from "@/interface/enums";
import type { Job } from "@/interface/job";
import { EpisodeEditor } from "@/pages/episodeDetail/components/EpisodeEditor";
import { EpisodeParamsPanel } from "@/pages/episodeDetail/components/EpisodeParamsPanel";
import { resolveEpisodeConflict } from "@/pages/episodeDetail/components/resolveEpisodeConflict";
import { selectCurrentEpisodeVersion } from "@/pages/episodeDetail/components/selectCurrentEpisodeVersion";
import { getErrorMessage, isApiError } from "@/utils/errorCode";
import { readJson, removeKey, writeJson } from "@/utils/storage";
import { useAppStore } from "@/stores/appStore";
import "@/pages/episode/episode.css";

interface EpisodeDraft {
  content: string;
  saved_at: string;
}

const EpisodeDetailPage = () => {
  const { episodeId } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { message, modal } = App.useApp();
  const lock = useParamLock();
  const preferences = useAppStore((state) => state.generation_preferences);
  const storyboardJobKey = episodeId
    ? `moying:job:storyboard-split:${episodeId}`
    : "";
  const [content, setContent] = useState("");
  const [editing, setEditing] = useState(false);
  const [targetDuration, setTargetDuration] = useState(90);
  const [shotDuration, setShotDuration] = useState(
    preferences.default_shot_duration_sec,
  );
  const [strategy, setStrategy] = useState<DurationStrategy>(
    preferences.duration_strategy,
  );
  const [baseVersion, setBaseVersion] = useState(1);
  const [dirty, setDirty] = useState(false);
  const [conflict, setConflict] = useState<VersionConflictState | null>(null);
  const [jobId, setJobId] = useState<string | null>(() =>
    readJson<string | null>(storyboardJobKey, null),
  );
  const [splitRequested, setSplitRequested] = useState(false);
  const initialized = useRef("");
  const resetDownstream = useRef(false);

  const episodeQuery = useQuery({
    queryKey: ["episode", episodeId],
    queryFn: () => getEpisode(episodeId as string),
    enabled: Boolean(episodeId),
  });
  const versionsQuery = useQuery({
    queryKey: ["episode-versions", episodeId],
    queryFn: () => getEpisodeVersions(episodeId as string),
    enabled: Boolean(episodeId),
  });
  const scriptQuery = useQuery({
    queryKey: ["script", episodeQuery.data?.script_id],
    queryFn: () => getScript(episodeQuery.data?.script_id as string),
    enabled: Boolean(episodeQuery.data?.script_id),
  });
  const activeJobsQuery = useActiveWorkflowJobs(
    { episodeId },
    { jobTypes: ["STORYBOARD_SPLIT"] },
  );
  const activeStoryboardJob =
    activeJobsQuery.jobs.find(
      (job) => job.input_summary.episode_id === episodeId,
    ) ?? activeJobsQuery.activeJob;
  const trackedJobId = activeStoryboardJob?.id ?? jobId;
  const jobQuery = useJobWatcher(trackedJobId, {
    onTerminal: (job: Job) => {
      removeKey(storyboardJobKey);
      setJobId(null);
      void invalidateActiveWorkflowJobs(queryClient, { episodeId });
      if (job.status === "SUCCEEDED" && episodeId) {
        message.success("分镜生成完成");
        queryClient.removeQueries({ queryKey: ["shots", episodeId] });
        queryClient.removeQueries({ queryKey: ["shot"] });
        void queryClient.invalidateQueries({ queryKey: ["episode", episodeId] });
        void queryClient.invalidateQueries({ queryKey: ["episode-versions", episodeId] });
        void queryClient.invalidateQueries({ queryKey: ["assets"] });
        void queryClient.invalidateQueries({ queryKey: ["videos"] });
        void queryClient.invalidateQueries({ queryKey: ["replacement-history"] });
        navigate(`/episodes/${episodeId}/storyboard`);
      } else {
        lock.unlock();
      }
    },
  });
  const currentVersion = selectCurrentEpisodeVersion(
    versionsQuery.data,
    episodeQuery.data?.current_version,
  );
  const draftKey = `moying:draft:episode:${episodeId}:${baseVersion}`;

  useEffect(() => {
    const episode = episodeQuery.data;
    if (!episode || !episodeId || !currentVersion) return;
    const key = `${episode.id}:${currentVersion.version}`;
    if (initialized.current === key) return;
    initialized.current = key;
    const draft = readJson<EpisodeDraft | null>(
      `moying:draft:episode:${episode.id}:${currentVersion.version}`,
      null,
    );
    setContent(draft?.content ?? currentVersion.content_markdown);
    setTargetDuration(episode.target_duration_sec);
    setBaseVersion(currentVersion.version);
    setDirty(Boolean(draft && draft.content !== currentVersion.content_markdown));
  }, [currentVersion, episodeId, episodeQuery.data]);

  useEffect(() => {
    if (!dirty || !episodeId || !content) return undefined;
    const timer = window.setInterval(() => {
      const saved = writeJson<EpisodeDraft>(draftKey, {
        content,
        saved_at: new Date().toISOString(),
      });
      if (!saved) message.warning("本地草稿保存失败，请手动保存");
    }, 10_000);
    return () => window.clearInterval(timer);
  }, [content, dirty, draftKey, episodeId, message]);

  const submit = async (split = false, forceVersion?: number) => {
    if (!episodeId || !content.trim()) {
      message.error("单集内容不能为空");
      return;
    }
    if (split) {
      try {
        const activeJobs = await getActiveJobs({ episode_id: episodeId });
        if (activeJobs.length > 0) {
          message.warning("下游任务正在进行中，请等待完成再进行此操作");
          return;
        }
      } catch (error) {
        message.error(getErrorMessage(error));
        return;
      }
    }
    lock.lock();
    try {
      const saved = await saveEpisode(episodeId, {
        content_markdown: content,
        target_duration_sec: targetDuration,
        base_version: forceVersion ?? baseVersion,
      });
      removeKey(draftKey);
      setBaseVersion(saved.current_version);
      setDirty(false);
      setEditing(false);
      void queryClient.invalidateQueries({ queryKey: ["episode", episodeId] });
      void queryClient.invalidateQueries({ queryKey: ["episode-versions", episodeId] });
      message.success(`已保存 v${saved.current_version}`);
      if (split) {
        setSplitRequested(true);
        const job = await splitEpisodeShots(episodeId, {
          episode_version: saved.current_version,
          target_duration_sec: targetDuration,
          default_shot_duration_sec: shotDuration,
          duration_strategy: strategy,
          reset_downstream: resetDownstream.current,
        });
        writeJson(storyboardJobKey, job.job_id);
        setJobId(job.job_id);
      } else {
        resetDownstream.current = false;
        setSplitRequested(false);
        lock.unlock();
      }
    } catch (error) {
      lock.unlock();
      if (isApiError(error) && error.code === "JOB_ACTIVE") {
        message.warning("下游任务正在进行中，请等待完成再进行此操作");
        return;
      }
      const conflictState = await resolveEpisodeConflict(
        episodeId,
        content,
        error,
        baseVersion + 1,
      );
      if (conflictState) {
        setConflict(conflictState);
      } else {
        message.error(getErrorMessage(error));
      }
    }
  };

  const conflictMutation = useMutation({
    mutationFn: () => submit(splitRequested, conflict?.latestVersion),
    onSuccess: () => setConflict(null),
  });

  const episode = episodeQuery.data;
  const busy = lock.locked || Boolean(jobQuery.data && !["SUCCEEDED", "FAILED", "CANCELLED"].includes(jobQuery.data.status));
  const hasDownstream =
    (episode?.shot_total ?? 0) > 0 ||
    (episode?.video_segment_total ?? 0) > 0 ||
    (episode?.episode_video_total ?? 0) > 0;
  const handleSplit = () => {
    if (!hasDownstream) {
      resetDownstream.current = false;
      void submit(true);
      return;
    }
    modal.confirm({
      title: "重新分镜确认",
      content:
        "重新分镜后，当前分镜及关联资产、视频会归档到历史版本，可在 7 天内恢复。是否继续？",
      okText: "确认继续",
      cancelText: "取消",
      okButtonProps: { danger: true },
      onOk: () => {
        resetDownstream.current = true;
        return submit(true);
      },
    });
  };

  return (
    <div className="page-wrap episode-detail-page">
      <PageHeader
        title={episode ? `第 ${String(episode.episode_no).padStart(2, "0")} 集 · ${episode.title}` : "单集编辑"}
        description="编辑单集内容与时长策略，保存后再创建拆分镜任务。"
        extra={
          <Space>
            <Button
              onClick={() =>
                navigate(
                  episode && scriptQuery.data
                    ? `/projects/${scriptQuery.data.project_id}/scripts/${episode.script_id}/episodes`
                    : "/projects",
                )
              }
            >
              返回剧集
            </Button>
            {(episode?.shot_total ?? 0) > 0 && (
              <Button
                loading={busy}
                disabled={busy}
                onClick={() => navigate(`/episodes/${episodeId}/storyboard`)}
              >
                进入分镜
              </Button>
            )}
            <Button
              type="primary"
              onClick={handleSplit}
              disabled={busy}
              loading={busy}
            >
              保存并分镜
            </Button>
          </Space>
        }
      />
      <AsyncState
        loading={episodeQuery.isLoading || versionsQuery.isLoading}
        error={episodeQuery.error ?? versionsQuery.error}
        onRetry={() => {
          void episodeQuery.refetch();
          void versionsQuery.refetch();
        }}
      >
        <div className="episode-detail-grid">
          <div className="episode-editor-column">
            <div className="editor-toolbar">
              <Space>
                <Tag color="blue">v{baseVersion}</Tag>
                <Tag>{episode?.shot_total ?? 0} 个分镜</Tag>
                {dirty && <Tag color="orange">草稿未保存</Tag>}
              </Space>
              <div className="toolbar-spacer" />
              <span className="muted-text">字段来自当前剧集服务端快照</span>
            </div>
            {jobQuery.data && (
              <div className="job-inline-card">
                <JobProgress job={jobQuery.data} />
              </div>
            )}
            <EpisodeEditor
              content={content}
              editing={editing}
              onChange={(value) => {
                setContent(value);
                setDirty(true);
              }}
              onEditingChange={setEditing}
            />
          </div>
          <aside className="episode-side-column">
            <EpisodeParamsPanel
              targetDuration={targetDuration}
              shotDuration={shotDuration}
              strategy={strategy}
              locked={busy}
              onTargetChange={(value) => {
                setTargetDuration(value);
                setDirty(true);
              }}
              onShotDurationChange={(value) => {
                setShotDuration(value);
              }}
              onStrategyChange={(value) => {
                setStrategy(value);
              }}
            />
            {(episode?.shot_total ?? 0) > 0 && (
              <Alert
                type="warning"
                showIcon
                message="上游内容变化后，下游分镜可能已过期"
                description="已有分镜不会被自动删除。重新分镜前请确认是否保留现有结果。"
              />
            )}
            <div className="info-card">
              <span className="eyebrow">提交顺序</span>
              <p>先保存单集内容，再使用当前三个时长字段创建拆分镜 Job。</p>
              <p>请求发出前冻结输入，失败时解冻并保留当前编辑内容。</p>
            </div>
          </aside>
        </div>
      </AsyncState>
      <VersionConflictModal
        conflict={conflict}
        loading={conflictMutation.isPending}
        onCancel={() => setConflict(null)}
        onConfirm={() => conflictMutation.mutate()}
        onUseLatest={() => {
          if (!conflict) return;
          setContent(conflict.latest);
          setBaseVersion(conflict.latestVersion);
          setDirty(false);
          setEditing(false);
          removeKey(draftKey);
          initialized.current = `${episodeId}:${conflict.latestVersion}`;
          setConflict(null);
        }}
      />
    </div>
  );
};

export default EpisodeDetailPage;

import { SaveOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  InputNumber,
  Segmented,
  Select,
  Space,
} from "antd";
import { useEffect, useState, type ReactNode } from "react";
import { getPreferences, updatePreferences } from "@/api/preference";
import type {
  UserPreferenceUpdatePayload,
  UserPreferences,
} from "@/interface/preference";
import { useAppStore } from "@/stores/appStore";
import { getErrorMessage } from "@/utils/errorCode";

const DEFAULT_DRAFT: UserPreferences = {
  default_aspect_ratio: "9:16",
  default_episode_count: 5,
  default_episode_duration_sec: 90,
  default_shot_duration_sec: 15,
  default_duration_strategy: "AI_ADAPTIVE",
  script_revision_limit: 2,
  episode_split_revision_limit: 2,
  storyboard_revision_limit: 2,
  analysis_depth: "STANDARD",
  analysis_max_chunks: 5,
  transient_retry_limit: 1,
  retry_backoff_seconds: 15,
  video_segment_strategy: "AUTO",
  asset_image_profile: "STANDARD",
};

const revisionRows = [
  {
    key: "script_revision_limit",
    label: "剧本生成",
    description: "Writer 与 Reviewer 的自动修订轮数",
    callHint: (value: number) =>
      `审核修订最多 ${2 * (value + 1)} 次，故事分析另计`,
  },
  {
    key: "episode_split_revision_limit",
    label: "分集",
    description: "输出格式或集数不符合要求时的重试次数",
    callHint: (value: number) => `最多 ${value + 1} 次模型调用`,
  },
  {
    key: "storyboard_revision_limit",
    label: "分镜",
    description: "Writer、资产抽取、内容审核与分镜审核的修订轮数",
    callHint: (value: number) => `总计最多 ${1 + 4 * (value + 1)} 次模型调用`,
  },
] as const;

const setGenerationStore = (preferences: UserPreferences): void => {
  useAppStore.getState().setGenerationPreferences({
    aspect_ratio: preferences.default_aspect_ratio,
    episode_count: preferences.default_episode_count,
    target_duration_sec: preferences.default_episode_duration_sec,
    default_shot_duration_sec: preferences.default_shot_duration_sec,
    duration_strategy: preferences.default_duration_strategy,
    script_revision_limit: preferences.script_revision_limit,
    episode_split_revision_limit: preferences.episode_split_revision_limit,
    storyboard_revision_limit: preferences.storyboard_revision_limit,
    analysis_depth: preferences.analysis_depth,
    analysis_max_chunks: preferences.analysis_max_chunks,
    transient_retry_limit: preferences.transient_retry_limit,
    retry_backoff_seconds: preferences.retry_backoff_seconds,
    video_segment_strategy: preferences.video_segment_strategy,
    asset_image_profile: preferences.asset_image_profile,
  });
};

const Field = ({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) => (
  <label className="preference-field">
    <span className="field-label">{label}</span>
    {children}
    {hint && <span className="preference-hint">{hint}</span>}
  </label>
);

export const RevisionLimitsPanel = () => {
  const { message } = App.useApp();
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState<UserPreferences>(DEFAULT_DRAFT);
  const preferencesQuery = useQuery({
    queryKey: ["preferences"],
    queryFn: getPreferences,
    staleTime: 60_000,
  });

  useEffect(() => {
    if (preferencesQuery.data) {
      setDraft(preferencesQuery.data);
    }
  }, [preferencesQuery.data]);

  const saveMutation = useMutation({
    mutationFn: (payload: UserPreferenceUpdatePayload) =>
      updatePreferences(payload),
    onSuccess: (preferences) => {
      queryClient.setQueryData(["preferences"], preferences);
      setDraft(preferences);
      setGenerationStore(preferences);
      message.success("生成设置已保存");
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });

  const update = <K extends keyof UserPreferences>(
    key: K,
    value: UserPreferences[K],
  ) => setDraft((current) => ({ ...current, [key]: value }));

  return (
    <section className="surface-card revision-settings">
      <div className="section-heading">
        <div>
          <span className="eyebrow">GENERATION DEFAULT</span>
          <h2>生成与重试</h2>
        </div>
        <Button
          type="primary"
          icon={<SaveOutlined />}
          loading={saveMutation.isPending}
          onClick={() => saveMutation.mutate(draft)}
        >
          保存生成设置
        </Button>
      </div>
      <Alert
        className="generation-risk-alert"
        type="warning"
        showIcon
        message="修订轮次、解析深度和自动重试越多，模型调用次数、限流、超时和失败率也会上升。"
        description="默认修订 2 轮、自动重试 1 次。设置为 0 可关闭对应自动修订或自动重试。"
      />

      <div className="settings-subsection">
        <div>
          <h3>节点表单初始值</h3>
          <p>用于预填后续节点表单；节点未显式提交时作为后端默认值。</p>
        </div>
        <div className="preference-grid">
          <Field label="默认集数">
            <InputNumber
              min={1}
              max={60}
              precision={0}
              value={draft.default_episode_count}
              onChange={(value) =>
                value !== null && update("default_episode_count", value)
              }
            />
          </Field>
          <Field label="单集时长（秒）">
            <InputNumber
              min={30}
              max={300}
              precision={0}
              value={draft.default_episode_duration_sec}
              onChange={(value) =>
                value !== null && update("default_episode_duration_sec", value)
              }
            />
          </Field>
          <Field label="单镜头参考时长（秒）">
            <InputNumber
              min={3}
              max={30}
              precision={0}
              value={draft.default_shot_duration_sec}
              onChange={(value) =>
                value !== null && update("default_shot_duration_sec", value)
              }
            />
          </Field>
          <Field label="默认画幅（待接入）" hint="后续接入视频生成流程后生效">
            <Select
              value={draft.default_aspect_ratio}
              options={[
                { value: "9:16", label: "9:16 竖屏" },
                { value: "16:9", label: "16:9 横屏" },
                { value: "1:1", label: "1:1 方形" },
              ]}
              onChange={(value) => update("default_aspect_ratio", value)}
            />
          </Field>
          <Field label="镜头时长策略">
            <Segmented
              value={draft.default_duration_strategy}
              options={[
                { value: "AI_ADAPTIVE", label: "AI 自适应" },
                { value: "FIXED", label: "固定参考" },
              ]}
              onChange={(value) =>
                update(
                  "default_duration_strategy",
                  value as UserPreferences["default_duration_strategy"],
                )
              }
            />
          </Field>
        </div>
      </div>

      <div className="settings-subsection">
        <div>
          <h3>审核修订轮数</h3>
          <p>只影响内容修订，不替代下方的瞬时失败自动重试。</p>
        </div>
        <div className="revision-grid">
          <div className="revision-item">
            <div>
              <strong>小说解析</strong>
              <p>小说解析和故事分析最多拆分的文本分块轮次</p>
            </div>
            <Space direction="vertical" align="end" size={4}>
              <InputNumber
                min={1}
                max={8}
                precision={0}
                value={draft.analysis_max_chunks}
                onChange={(value) =>
                  value !== null && update("analysis_max_chunks", value)
                }
              />
              <span className="revision-call-hint">
                最多 {draft.analysis_max_chunks} 次分析调用
              </span>
            </Space>
          </div>
          {revisionRows.map((row) => {
            const value = draft[row.key];
            return (
              <div className="revision-item" key={row.key}>
                <div>
                  <strong>{row.label}</strong>
                  <p>{row.description}</p>
                </div>
                <Space direction="vertical" align="end" size={4}>
                  <InputNumber
                    min={0}
                    max={5}
                    precision={0}
                    value={value}
                    onChange={(next) =>
                      next !== null && update(row.key, next)
                    }
                  />
                  <span className="revision-call-hint">
                    {row.callHint(value)}
                  </span>
                </Space>
              </div>
            );
          })}
        </div>
      </div>

      <div className="settings-subsection">
        <div>
          <h3>重试与媒体策略</h3>
          <p>自动重试越多、视频片段越短，模型调用次数越高。</p>
        </div>
        <div className="preference-grid">
          <Field label="瞬时失败自动重试">
            <InputNumber
              min={0}
              max={3}
              precision={0}
              value={draft.transient_retry_limit}
              onChange={(value) =>
                value !== null && update("transient_retry_limit", value)
              }
            />
            <span className="preference-hint">
              当前最多额外 {draft.transient_retry_limit} 次调用
            </span>
          </Field>
          <Field label="重试间隔（秒）">
            <InputNumber
              min={5}
              max={120}
              step={5}
              precision={0}
              value={draft.retry_backoff_seconds}
              onChange={(value) =>
                value !== null && update("retry_backoff_seconds", value)
              }
            />
          </Field>
          <Field label="视频分段策略">
            <Select
              value={draft.video_segment_strategy}
              options={[
                { value: "AUTO", label: "自动：5/10 秒混合" },
                { value: "PREFER_10S", label: "优先 10 秒，调用更少" },
                { value: "PREFER_5S", label: "优先 5 秒，调用更多" },
              ]}
              onChange={(value) => update("video_segment_strategy", value)}
            />
          </Field>
          <Field label="资产图版式">
            <Select
              value={draft.asset_image_profile}
              options={[
                { value: "STANDARD", label: "标准：角色设定图/三视图" },
                { value: "THREE_VIEW", label: "统一三视图" },
                { value: "SINGLE_VIEW", label: "单正面设定图" },
              ]}
              onChange={(value) => update("asset_image_profile", value)}
            />
          </Field>
        </div>
      </div>
    </section>
  );
};

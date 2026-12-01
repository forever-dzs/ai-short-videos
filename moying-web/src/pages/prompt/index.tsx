import {
  FileTextOutlined,
  RollbackOutlined,
  SaveOutlined,
} from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Input, Skeleton, Tag } from "antd";
import { useEffect, useMemo, useState } from "react";
import {
  getPromptTemplates,
  restorePromptTemplate,
  updatePromptTemplate,
} from "@/api/prompt";
import { AsyncState, PageHeader } from "@/components/common";
import type { PromptTemplate } from "@/interface/prompt";
import { formatDateTime } from "@/utils/format";
import { getErrorMessage } from "@/utils/errorCode";
import "@/pages/prompt/prompt.css";

const PromptManagePage = () => {
  const { message, modal } = App.useApp();
  const queryClient = useQueryClient();
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [draft, setDraft] = useState("");

  const promptsQuery = useQuery({
    queryKey: ["prompt-templates"],
    queryFn: getPromptTemplates,
  });
  const prompts = useMemo(
    () => promptsQuery.data ?? [],
    [promptsQuery.data],
  );
  const selected = useMemo(
    () =>
      prompts.find((prompt) => prompt.prompt_key === selectedKey) ??
      prompts[0] ??
      null,
    [prompts, selectedKey],
  );

  useEffect(() => {
    if (!selectedKey && prompts[0]) setSelectedKey(prompts[0].prompt_key);
  }, [prompts, selectedKey]);
  useEffect(() => {
    if (selected) setDraft(selected.content);
  }, [selected]);

  const saveMutation = useMutation({
    mutationFn: (prompt: PromptTemplate) =>
      updatePromptTemplate(prompt.prompt_key, { content: draft }),
    onSuccess: (saved) => {
      queryClient.setQueryData<PromptTemplate[]>(
        ["prompt-templates"],
        (current) =>
          current?.map((prompt) =>
            prompt.prompt_key === saved.prompt_key ? saved : prompt,
          ),
      );
      setDraft(saved.content);
      message.success("提示词已保存，新启动的任务将使用此版本");
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });
  const restoreMutation = useMutation({
    mutationFn: (promptKey: string) => restorePromptTemplate(promptKey),
    onSuccess: (restored) => {
      queryClient.setQueryData<PromptTemplate[]>(
        ["prompt-templates"],
        (current) =>
          current?.map((prompt) =>
            prompt.prompt_key === restored.prompt_key ? restored : prompt,
          ),
      );
      setDraft(restored.default_content);
      message.success("已恢复系统默认提示词");
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });

  const missingPlaceholders = selected
    ? selected.required_placeholders.filter(
        (placeholder) => !draft.includes(placeholder),
      )
    : [];
  const dirty = Boolean(selected && draft !== selected.content);

  const restore = (prompt: PromptTemplate) => {
    modal.confirm({
      title: `恢复“${prompt.title}”的默认提示词？`,
      content: "当前自定义内容会被清除，之后启动的新任务将使用系统默认提示词。",
      okText: "恢复默认",
      onOk: () => restoreMutation.mutateAsync(prompt.prompt_key),
    });
  };

  return (
    <div className="page-wrap">
      <PageHeader
        title="提示词管理"
        description="自定义生成剧本、分镜和资产视觉时的创作要求；系统规则与输出结构保持不变。"
      />
      <Alert
        className="prompt-snapshot-alert"
        type="info"
        showIcon
        message="保存后对之后启动的任务生效"
        description="已经开始执行的任务会继续使用启动时固定的提示词，不会中途切换。"
      />
      <AsyncState
        loading={promptsQuery.isLoading}
        error={promptsQuery.error}
        empty={prompts.length === 0}
        emptyText="暂无支持自定义的提示词"
        onRetry={() => void promptsQuery.refetch()}
      >
        <div className="prompt-workbench">
          <aside className="prompt-nav" aria-label="提示词列表">
            <div className="prompt-nav-heading">
              <FileTextOutlined />
              <span>创作提示词</span>
            </div>
            {prompts.map((prompt) => (
              <button
                type="button"
                className={`prompt-nav-item ${
                  selected?.prompt_key === prompt.prompt_key ? "is-active" : ""
                }`}
                key={prompt.prompt_key}
                onClick={() => {
                  if (dirty) {
                    modal.confirm({
                      title: "放弃未保存的修改？",
                      content: "切换提示词后当前编辑内容不会保留。",
                      okText: "放弃修改",
                      onOk: () => {
                        setSelectedKey(prompt.prompt_key);
                        setDraft(prompt.content);
                      },
                    });
                    return;
                  }
                  setSelectedKey(prompt.prompt_key);
                  setDraft(prompt.content);
                }}
              >
                <span className="prompt-nav-copy">
                  <strong>{prompt.title}</strong>
                  <small>{prompt.description}</small>
                </span>
                {prompt.is_customized && <Tag color="blue">已自定义</Tag>}
              </button>
            ))}
          </aside>

          {selected ? (
            <section className="surface-card prompt-editor">
              <div className="prompt-editor-head">
                <div>
                  <div className="prompt-title-row">
                    <h2>{selected.title}</h2>
                    {selected.is_customized && (
                      <Tag color="blue">自定义 v{selected.custom_version}</Tag>
                    )}
                    {dirty && <Tag color="orange">未保存</Tag>}
                  </div>
                  <p>{selected.description}</p>
                </div>
                <div className="prompt-editor-actions">
                  <Button
                    type="text"
                    icon={<RollbackOutlined />}
                    className="prompt-restore-button"
                    disabled={!selected.is_customized || restoreMutation.isPending}
                    loading={
                      restoreMutation.isPending &&
                      restoreMutation.variables === selected.prompt_key
                    }
                    onClick={() => restore(selected)}
                  >
                    恢复默认
                  </Button>
                  <Button
                    type="text"
                    icon={<SaveOutlined />}
                    className="prompt-save-button"
                    disabled={!dirty || missingPlaceholders.length > 0}
                    loading={saveMutation.isPending}
                    onClick={() => saveMutation.mutate(selected)}
                  >
                    保存修改
                  </Button>
                </div>
              </div>

              <div className="prompt-variable-row">
                <span>必需变量</span>
                {selected.required_placeholders.map((placeholder) => (
                  <Tag key={placeholder}>{placeholder}</Tag>
                ))}
                {selected.updated_at && (
                  <small>最近保存 {formatDateTime(selected.updated_at)}</small>
                )}
              </div>
              {missingPlaceholders.length > 0 && (
                <Alert
                  type="error"
                  showIcon
                  message={`缺少必需变量：${missingPlaceholders.join("、")}`}
                />
              )}
              <Input.TextArea
                className="prompt-editor-textarea"
                value={draft}
                rows={20}
                maxLength={60000}
                showCount
                spellCheck={false}
                onChange={(event) => setDraft(event.target.value)}
              />

              <div className="prompt-locked-rules">
                <strong>系统固定规则</strong>
                <ul>
                  {selected.locked_rules.map((rule) => (
                    <li key={rule}>{rule}</li>
                  ))}
                </ul>
              </div>
            </section>
          ) : (
            <Skeleton active />
          )}
        </div>
      </AsyncState>
    </div>
  );
};

export default PromptManagePage;

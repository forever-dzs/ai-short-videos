import { UndoOutlined } from "@ant-design/icons";
import { Button, Checkbox, Image, Modal, Tag } from "antd";
import { useEffect, useState } from "react";
import { MarkdownEditor } from "@/components/markdown";
import { ASSET_TYPE_LABEL } from "@/interface/enums";
import type { ShotDetail } from "@/interface/shot";

interface PromptDialogProps {
  detail: ShotDetail | null;
  open: boolean;
  loading: boolean;
  onClose: () => void;
  onSubmit: (
    prompt: string,
    useDefault: boolean,
    referenceAssetVersionIds: string[],
  ) => void;
}

const assetTypeLabel = (asset: ShotDetail["shot"]["assets"][number]) =>
  ASSET_TYPE_LABEL[asset.asset_type];

const buildReferenceBlock = (
  assets: ShotDetail["shot"]["assets"],
  selectedIds: Set<string>,
) => {
  const selected = assets.filter(
    (asset) =>
      asset.reference_status === "ACTIVE" &&
      asset.thumbnail_url &&
      selectedIds.has(asset.asset_version_id),
  );
  if (selected.length === 0) return "";
  const mappings = selected.map(
    (asset, index) =>
      `- 参考图 ${index + 1}：${assetTypeLabel(asset)}「${asset.asset_name}」`,
  );
  const definitions = selected
    .filter((asset) => asset.asset_description || asset.asset_prompt)
    .map(
      (asset) =>
        `- ${assetTypeLabel(asset)}「${asset.asset_name}」：${
          asset.asset_description || asset.asset_prompt
        }`,
    );
  return [
    "### 参考图",
    mappings.join("\n"),
    definitions.length > 0 ? "### 资产设定" : "",
    definitions.join("\n"),
    "保持参考图中的角色五官、发型、服装和场景结构一致，不要替换人物或环境。",
  ]
    .filter(Boolean)
    .join("\n\n");
};

const syncReferenceBlock = (
  prompt: string,
  assets: ShotDetail["shot"]["assets"],
  selectedIds: Set<string>,
) => {
  const base = prompt.split(/\n*### 参考图(?:\n|$)/)[0].trimEnd();
  const block = buildReferenceBlock(assets, selectedIds);
  if (!block) return base;
  return base ? `${base}\n\n${block}` : block;
};

export const PromptDialog = ({
  detail,
  open,
  loading,
  onClose,
  onSubmit,
}: PromptDialogProps) => {
  const [prompt, setPrompt] = useState("");
  const [useDefault, setUseDefault] = useState(true);
  const [editing, setEditing] = useState(false);
  const [selectedReferenceIds, setSelectedReferenceIds] = useState<Set<string>>(
    new Set(),
  );
  const [initialReferenceIds, setInitialReferenceIds] = useState<Set<string>>(
    new Set(),
  );
  const imageAssets =
    detail?.shot.assets.filter(
      (asset) =>
        asset.reference_status === "ACTIVE" && Boolean(asset.thumbnail_url),
    ) ?? [];
  const referenceOrder = new Map<string, number>();
  imageAssets
    .filter((asset) => selectedReferenceIds.has(asset.asset_version_id))
    .forEach((asset) => {
      referenceOrder.set(asset.asset_version_id, referenceOrder.size + 1);
    });

  useEffect(() => {
    if (!detail || !open) return;
    const defaultPrompt = detail.video_prompt_preview || detail.version.video_prompt || "";
    setPrompt(detail.version.video_prompt_override ?? defaultPrompt);
    setUseDefault(!detail.version.video_prompt_override);
    setEditing(false);
    const availableReferenceAssets = detail.shot.assets.filter(
      (asset) =>
        asset.reference_status === "ACTIVE" && Boolean(asset.thumbnail_url),
    );
    const enabledReferenceIds = new Set(
      availableReferenceAssets
        .filter((asset) => asset.prompt_reference_enabled)
        .map((asset) => asset.asset_version_id),
    );
    setSelectedReferenceIds(enabledReferenceIds);
    setInitialReferenceIds(new Set(enabledReferenceIds));
  }, [detail, open]);

  const handleChange = (value: string) => {
    setPrompt(value);
    setUseDefault(false);
  };

  const restoreDefault = () => {
    if (!detail) return;
    const defaultPrompt = detail.video_prompt_preview || detail.version.video_prompt || "";
    setPrompt(syncReferenceBlock(defaultPrompt, imageAssets, selectedReferenceIds));
    setUseDefault(true);
    setEditing(false);
  };

  const handleSubmit = () => {
    const referencesChanged =
      selectedReferenceIds.size !== initialReferenceIds.size ||
      [...selectedReferenceIds].some((id) => !initialReferenceIds.has(id));
    if (useDefault && !detail?.version.video_prompt_override && !referencesChanged) {
      onClose();
      return;
    }
    onSubmit(prompt, useDefault, [...selectedReferenceIds]);
  };

  const toggleReference = (assetVersionId: string, checked: boolean) => {
    const next = new Set(selectedReferenceIds);
    if (checked) next.add(assetVersionId);
    else next.delete(assetVersionId);
    setSelectedReferenceIds(next);
    setPrompt(syncReferenceBlock(prompt, imageAssets, next));
  };

  return (
    <Modal
      title={detail ? `镜头 ${String(detail.shot.shot_no).padStart(2, "0")} · 提示词` : "提示词"}
      open={open}
      width="min(780px, calc(100vw - 32px))"
      okText="保存"
      cancelText="取消"
      cancelButtonProps={{ autoInsertSpace: false }}
      okButtonProps={{ disabled: !prompt.trim(), loading, autoInsertSpace: false }}
      onOk={handleSubmit}
      onCancel={onClose}
      centered
      destroyOnHidden
      className="prompt-dialog"
      styles={{ body: { maxHeight: "calc(100vh - 190px)", overflowY: "auto" } }}
    >
      {detail && (
        <div className="prompt-dialog-stack">
          <div className="prompt-dialog-toolbar">
            <p className="prompt-field-help">
              输入框展示本次实际发送给模型的完整文本。
            </p>
            <Button
              type="link"
              size="small"
              icon={<UndoOutlined />}
              className="prompt-restore-default"
              disabled={useDefault}
              onClick={restoreDefault}
            >
              恢复默认文本
            </Button>
          </div>
          <MarkdownEditor
            content={prompt}
            editing={editing}
            onEditingChange={setEditing}
            onChange={handleChange}
            ariaLabel="视频提示词 Markdown 内容"
            className="prompt-markdown-editor"
          />
          {imageAssets.length > 0 && (
            <div className="prompt-assets">
              <div className="prompt-assets-heading">
                <h4 className="section-label">资产参考图</h4>
              </div>
              <div className="prompt-asset-list">
                {imageAssets.map((asset) => {
                  const rank = referenceOrder.get(asset.asset_version_id);
                  const selected = selectedReferenceIds.has(asset.asset_version_id);
                  return (
                    <div
                      className={`prompt-asset-row${selected ? "" : " is-reference-disabled"}`}
                      key={asset.asset_version_id}
                    >
                      <Checkbox
                        checked={selected}
                        onChange={(event) =>
                          toggleReference(asset.asset_version_id, event.target.checked)
                        }
                        aria-label={`引用 ${asset.asset_name}`}
                      />
                      <div className="prompt-asset-thumb">
                        <Image
                          src={asset.thumbnail_url ?? ""}
                          alt={asset.asset_name}
                          width={44}
                          height={44}
                          preview={false}
                        />
                      </div>
                      <div className="prompt-asset-copy">
                        <div>
                          <strong>{asset.asset_name}</strong>
                          <span>
                            {ASSET_TYPE_LABEL[asset.asset_type]} · {asset.relation_type}
                          </span>
                        </div>
                        {asset.asset_description && <p>{asset.asset_description}</p>}
                      </div>
                      {rank ? (
                        <Tag className="prompt-asset-status" color="blue">
                          参考图 {rank}
                        </Tag>
                      ) : (
                        <Tag className="prompt-asset-status">未引用</Tag>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </Modal>
  );
};

import { Alert, Button, Checkbox, Input, Modal, Tag } from "antd";
import { useEffect, useMemo, useRef, useState } from "react";
import type { AssetGenerationItem } from "@/interface/asset";
import { ASSET_TYPE_LABEL } from "@/interface/enums";
import type { ShotAssetRef, ShotDetail } from "@/interface/shot";

interface AssetGenDialogProps {
  detail: ShotDetail | null;
  open: boolean;
  loading: boolean;
  hasImageModel: boolean;
  assetJobIds?: Record<string, string>;
  onClose: () => void;
  onSubmit: (items: AssetGenerationItem[]) => void;
}

const buildFallbackPrompt = (asset: ShotAssetRef): string => {
  if (asset.asset_type === "CHARACTER") {
    return `角色「${asset.asset_name}」的外貌、服装、气质、年龄、发型、配色和标志性细节。`;
  }
  if (asset.asset_type === "SCENE") {
    return `场景「${asset.asset_name}」的空间结构、时间、天气、光线、材质、氛围和视觉风格。`;
  }
  return `道具「${asset.asset_name}」的形状、材质、颜色、结构、比例和使用状态。`;
};

const getDefaultPrompt = (asset: ShotAssetRef): string =>
  asset.asset_prompt?.trim() ||
  asset.asset_description?.trim() ||
  buildFallbackPrompt(asset);

const getPromptSource = (asset: ShotAssetRef): string =>
  asset.asset_prompt?.trim()
    ? "AI 默认提示词"
    : asset.asset_description?.trim()
      ? "资产描述"
      : "默认模板";

export const AssetGenDialog = ({
  detail,
  open,
  loading,
  hasImageModel,
  assetJobIds,
  onClose,
  onSubmit,
}: AssetGenDialogProps) => {
  const assets = useMemo(() => {
    const unique = new Map<string, ShotAssetRef>();
    (detail?.shot.assets ?? []).forEach((asset) => {
      if (
        asset.reference_status !== "ASSET_DELETED" &&
        !unique.has(asset.asset_id)
      ) {
        unique.set(asset.asset_id, asset);
      }
    });
    return [...unique.values()];
  }, [detail]);
  const deletedReferenceCount =
    detail?.shot.assets.filter(
      (asset) => asset.reference_status === "ASSET_DELETED",
    ).length ?? 0;
  const needsImageCount =
    detail?.shot.assets.filter(
      (asset) =>
        asset.reference_status === "NO_IMAGE" ||
        asset.reference_status === "MEDIA_UNAVAILABLE",
    )
      .length ?? 0;
  const referencedAssetCount =
    assets.filter((asset) => asset.relation_source === "REFERENCE").length;
  const [selectedAssetIds, setSelectedAssetIds] = useState<Set<string>>(new Set());
  const [prompts, setPrompts] = useState<Record<string, string>>({});

  const initializedFor = useRef("");
  const assetKey = assets.map((asset) => asset.asset_id).join(",");

  useEffect(() => {
    if (!open) {
      initializedFor.current = "";
      return;
    }
    if (initializedFor.current === assetKey) return;
    initializedFor.current = assetKey;
    setSelectedAssetIds(new Set());
    setPrompts((current) => {
      const next = Object.fromEntries(
        assets.map((asset) => [asset.asset_id, getDefaultPrompt(asset)]),
      );
      const unchanged =
        Object.keys(next).length === Object.keys(current).length &&
        Object.entries(next).every(([key, value]) => current[key] === value);
      return unchanged ? current : next;
    });
  }, [assets, assetKey, open]);

  const selectedAssets = assets.filter((asset) => selectedAssetIds.has(asset.asset_id));
  const missingPrompt = selectedAssets.some(
    (asset) => !(prompts[asset.asset_id] ?? "").trim(),
  );
  const availableAssets = assets.filter(
    (asset) =>
      asset.relation_source !== "REFERENCE" &&
      !assetJobIds?.[asset.asset_id],
  );

  const resetPrompt = (asset: ShotAssetRef) => {
    setPrompts((current) => ({
      ...current,
      [asset.asset_id]: getDefaultPrompt(asset),
    }));
  };

  const toggleAsset = (assetId: string) => {
    const asset = assets.find((item) => item.asset_id === assetId);
    if (
      !asset ||
      asset.relation_source === "REFERENCE" ||
      assetJobIds?.[assetId]
    ) {
      return;
    }
    setSelectedAssetIds((current) => {
      const next = new Set(current);
      if (next.has(assetId)) next.delete(assetId);
      else next.add(assetId);
      return next;
    });
  };

  return (
    <Modal
      title="生成资产图"
      open={open}
      okText={
        selectedAssets.length > 0
          ? `创建 ${selectedAssets.length} 个生成任务`
          : "创建生成任务"
      }
      cancelText="取消"
      confirmLoading={loading}
      okButtonProps={{
        disabled:
          !hasImageModel ||
          selectedAssets.length === 0 ||
          missingPrompt ||
          selectedAssets.some((asset) => Boolean(assetJobIds?.[asset.asset_id])),
      }}
      onOk={() => {
        if (!selectedAssets.length || missingPrompt) return;
        onSubmit(
          selectedAssets.map((asset) => ({
            asset_id: asset.asset_id,
            asset_type: asset.asset_type,
            asset_name: asset.asset_name,
            prompt: prompts[asset.asset_id] ?? "",
          })),
        );
      }}
      onCancel={onClose}
      destroyOnHidden
    >
      <div className="dialog-stack">
        {!hasImageModel && (
          <Alert
            type="warning"
            showIcon
            message="没有可用的图片模型"
            description="请先在设置页配置并启用图片模型，再创建资产图生成任务。"
          />
        )}
        {(deletedReferenceCount > 0 ||
          needsImageCount > 0 ||
          referencedAssetCount > 0) && (
          <Alert
            type="info"
            showIcon
            className="asset-gen-notice"
            message={[
              needsImageCount > 0 ? `${needsImageCount} 个资产待生成图片` : null,
              referencedAssetCount > 0
                ? `${referencedAssetCount} 个引用资产已置灰`
                : null,
              deletedReferenceCount > 0
                ? `${deletedReferenceCount} 个已删除资产已隐藏`
                : null,
            ]
              .filter(Boolean)
              .join("；")}
          />
        )}
        <div>
          <div className="field-label">生成目标</div>
          <div className="asset-select-list">
            {assets.map((asset) => {
              const selected = selectedAssetIds.has(asset.asset_id);
              const generating = Boolean(assetJobIds?.[asset.asset_id]);
              const referenced = asset.relation_source === "REFERENCE";
              const locked = generating || referenced;
              return (
                <div
                  className={`asset-select-row${selected ? " is-selected" : ""}${
                    locked ? " is-locked" : ""
                  }`}
                  key={asset.asset_id}
                >
                  <Checkbox
                    checked={selected}
                    disabled={locked}
                    aria-label={
                      referenced
                        ? `${asset.asset_name} 引用资产`
                        : `选择 ${asset.asset_name}`
                    }
                    onChange={() => toggleAsset(asset.asset_id)}
                  />
                  <div className="asset-select-summary">
                    <div className="asset-select-title">
                      <strong>{asset.asset_name}</strong>
                      <Tag>{ASSET_TYPE_LABEL[asset.asset_type]}</Tag>
                      {referenced && <Tag color="green">引用资产</Tag>}
                      {generating && <Tag color="processing">生成中</Tag>}
                    </div>
                    <span className="muted-text">
                      {asset.asset_type === "CHARACTER"
                        ? "三视图 + 十二表情图"
                        : "三视图"}
                    </span>
                  </div>
                  {selected && (
                    <div className="asset-prompt-field">
                      <div className="asset-prompt-heading">
                        <span className="field-label">图片提示词</span>
                        <span className="asset-prompt-source">
                          {getPromptSource(asset)}
                        </span>
                        <Button
                          size="small"
                          type="link"
                          onClick={() => resetPrompt(asset)}
                        >
                          恢复默认
                        </Button>
                      </div>
                      <Input.TextArea
                        rows={4}
                        value={prompts[asset.asset_id] ?? ""}
                        onChange={(event) =>
                          setPrompts((current) => ({
                            ...current,
                            [asset.asset_id]: event.target.value,
                          }))
                        }
                        placeholder="请填写该资产的图片提示词"
                      />
                    </div>
                  )}
                </div>
              );
            })}
          </div>
          {assets.length === 0 && (
            <div className="muted-text asset-gen-target">当前镜头没有可生成的资产。</div>
          )}
          {selectedAssets.length > 0 && missingPrompt && (
            <div className="asset-prompt-error">已选资产的图片提示词不能为空。</div>
          )}
          {availableAssets.length === 0 && assets.length > 0 && (
            <div className="muted-text asset-gen-target">
              当前镜头资产均已被引用或正在生成中。
            </div>
          )}
        </div>
        <div className="asset-version-rule">
          <strong>版本规则</strong>
          <span>首次补全当前版本；已有图片时生成新版本并保留旧版。</span>
        </div>
      </div>
    </Modal>
  );
};

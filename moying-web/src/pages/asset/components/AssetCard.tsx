import { PictureOutlined } from "@ant-design/icons";
import { Checkbox, Tag } from "antd";
import type { Asset } from "@/interface/asset";
import { ASSET_TYPE_LABEL } from "@/interface/enums";

interface AssetCardProps {
  asset: Asset;
  selectionMode: boolean;
  selected: boolean;
  disabled?: boolean;
  onToggle: () => void;
  onOpen: () => void;
}

export const AssetCard = ({
  asset,
  selectionMode,
  selected,
  disabled = false,
  onToggle,
  onOpen,
}: AssetCardProps) => (
  <article
    className={`asset-card ${selected ? "is-selected" : ""} ${
      disabled ? "is-disabled" : ""
    }`}
    onClick={selectionMode ? (disabled ? undefined : onToggle) : onOpen}
  >
    {selectionMode && (
      <span className="asset-checkbox" onClick={(event) => event.stopPropagation()}>
        <Checkbox
          checked={selected}
          disabled={disabled}
          onChange={onToggle}
          aria-label={`选择 ${asset.name}`}
        />
      </span>
    )}
    <div
      className={`asset-cover ${asset.thumbnail_url ? "" : "is-placeholder"}`}
      style={
        asset.thumbnail_url
          ? {
              backgroundImage: `linear-gradient(180deg, rgba(5,10,20,.02), rgba(5,10,20,.58)), url(${asset.thumbnail_url})`,
            }
          : undefined
      }
    >
      <span className="asset-version">v{asset.current_version}</span>
      {disabled && <span className="asset-bound-tag">已引用</span>}
      {asset.thumbnail_url ? (
        <span className="asset-name-overlay">{asset.name}</span>
      ) : (
        <div className="asset-cover-empty">
          <PictureOutlined />
          <span>暂无可用资产图</span>
        </div>
      )}
    </div>
    <div className="asset-card-body">
      <div className="asset-card-title">
        <strong>{asset.name}</strong>
        <Tag>{ASSET_TYPE_LABEL[asset.asset_type]}</Tag>
      </div>
      <p>{asset.description ?? "暂无资产说明"}</p>
      <div className="asset-card-meta">
        <span>
          <PictureOutlined /> 当前 v{asset.current_version}
        </span>
        <span className="asset-reference-count">{asset.reference_count} 个分镜关联</span>
      </div>
    </div>
  </article>
);

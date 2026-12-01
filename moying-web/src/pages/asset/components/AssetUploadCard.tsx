import { PlusOutlined } from "@ant-design/icons";

interface AssetUploadCardProps {
  disabled?: boolean;
  onClick: () => void;
}

export const AssetUploadCard = ({
  disabled = false,
  onClick,
}: AssetUploadCardProps) => (
  <button
    type="button"
    className="asset-upload-card"
    disabled={disabled}
    onClick={onClick}
  >
    <span className="asset-upload-card-icon">
      <PlusOutlined />
    </span>
    <strong>上传资产图</strong>
    <span>最多 5 张 · 每张 8MB</span>
  </button>
);

import {
  CloseOutlined,
  FileImageOutlined,
  InboxOutlined,
} from "@ant-design/icons";
import { App, Button, Input, Modal, Progress, Segmented } from "antd";
import { useEffect, useRef, useState } from "react";
import type { Project } from "@/interface/project";
import {
  ASSET_TYPES,
  ASSET_TYPE_LABEL,
  type AssetType,
} from "@/interface/enums";
import {
  ASSET_IMAGE_ACCEPT,
  MAX_ASSET_IMAGE_COUNT,
  formatFileSize,
  validateAssetImageFiles,
} from "@/pages/asset/assetImageUpload";

interface AssetImageUploadSubmission {
  files: File[];
  assetType: AssetType;
  name: string;
  description: string;
}

interface AssetImageUploadDialogProps {
  open: boolean;
  project: Project | null;
  uploading: boolean;
  progress: number | null;
  onClose: () => void;
  onUpload: (payload: AssetImageUploadSubmission) => Promise<void>;
}

export const AssetImageUploadDialog = ({
  open,
  project,
  uploading,
  progress,
  onClose,
  onUpload,
}: AssetImageUploadDialogProps) => {
  const { message } = App.useApp();
  const inputRef = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [assetType, setAssetType] = useState<AssetType>("CHARACTER");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [submitted, setSubmitted] = useState(false);

  useEffect(() => {
    if (!open) {
      setFiles([]);
      setAssetType("CHARACTER");
      setName("");
      setDescription("");
      setSubmitted(false);
    }
  }, [open]);

  const chooseFiles = (nextFiles: File[]) => {
    const error = validateAssetImageFiles(nextFiles);
    if (error) {
      message.error(error);
      return;
    }
    setFiles(nextFiles);
  };

  const removeFile = (index: number) => {
    setFiles((current) => current.filter((_, fileIndex) => fileIndex !== index));
  };

  const submit = () => {
    setSubmitted(true);
    const trimmedName = name.trim();
    const trimmedDescription = description.trim();
    if (!trimmedName || !trimmedDescription) {
      message.error("请填写资产名称和资产说明");
      return;
    }
    void onUpload({
      files,
      assetType,
      name: trimmedName,
      description: trimmedDescription,
    });
  };

  return (
    <Modal
      open={open}
      title="上传资产图"
      width={520}
      onCancel={uploading ? undefined : onClose}
      maskClosable={!uploading}
      closable={!uploading}
      footer={[
        <Button key="cancel" disabled={uploading} onClick={onClose}>
          取消
        </Button>,
        <Button
          key="upload"
          type="primary"
          loading={uploading}
          disabled={files.length === 0}
          onClick={submit}
        >
          {uploading ? "正在上传" : "上传并添加"}
        </Button>,
      ]}
    >
      <div className="asset-upload-dialog">
        <div className="asset-upload-project">
          <span>{project?.name ?? "项目"}</span>
          <small>
            最多 {MAX_ASSET_IMAGE_COUNT} 张 · 每张 8MB 以内
          </small>
        </div>

        <label className="asset-upload-field">
          <span>
            资产名称 <em>*</em>
          </span>
          <Input
            id="asset-upload-name"
            value={name}
            maxLength={255}
            disabled={uploading}
            status={submitted && !name.trim() ? "error" : undefined}
            placeholder="请输入资产名称"
            onChange={(event) => setName(event.target.value)}
          />
          {submitted && !name.trim() && (
            <small className="asset-upload-field-error">请输入资产名称</small>
          )}
        </label>

        <label className="asset-upload-field">
          <span>
            资产说明 <em>*</em>
          </span>
          <Input.TextArea
            id="asset-upload-description"
            value={description}
            rows={3}
            maxLength={10000}
            showCount
            disabled={uploading}
            status={submitted && !description.trim() ? "error" : undefined}
            placeholder="请输入资产说明"
            onChange={(event) => setDescription(event.target.value)}
          />
          {submitted && !description.trim() && (
            <small className="asset-upload-field-error">请输入资产说明</small>
          )}
        </label>

        <div className="asset-upload-type">
          <span>资产类型</span>
          <Segmented
            block
            value={assetType}
            disabled={uploading}
            options={ASSET_TYPES.map((value) => ({
              value,
              label: ASSET_TYPE_LABEL[value],
            }))}
            onChange={(value) => setAssetType(value as AssetType)}
          />
        </div>

        <input
          ref={inputRef}
          type="file"
          hidden
          multiple
          accept={ASSET_IMAGE_ACCEPT}
          onChange={(event) => {
            chooseFiles(Array.from(event.target.files ?? []));
            event.target.value = "";
          }}
        />
        <button
          type="button"
          className="asset-upload-dropzone"
          disabled={uploading}
          onClick={() => inputRef.current?.click()}
        >
          <InboxOutlined />
          <strong>选择图片</strong>
          <span>JPG、JPEG、PNG、WebP</span>
        </button>

        {files.length > 0 && (
          <div className="asset-upload-files">
            {files.map((file, index) => (
              <div className="asset-upload-file" key={`${file.name}-${file.size}-${index}`}>
                <FileImageOutlined />
                <span title={file.name}>{file.name}</span>
                <small>{formatFileSize(file.size)}</small>
                <Button
                  type="text"
                  size="small"
                  aria-label={`移除 ${file.name}`}
                  icon={<CloseOutlined />}
                  disabled={uploading}
                  onClick={() => removeFile(index)}
                />
              </div>
            ))}
          </div>
        )}

        {progress !== null && (
          <Progress
            percent={Math.round(progress)}
            size="small"
            status={progress === 100 ? "success" : "active"}
          />
        )}
      </div>
    </Modal>
  );
};

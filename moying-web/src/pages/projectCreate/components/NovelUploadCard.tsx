import { FileTextOutlined, InboxOutlined } from "@ant-design/icons";
import { Alert, App, Progress, Upload } from "antd";
import type { UploadFile } from "antd";
import type { Novel } from "@/interface/novel";
import { formatWordCount } from "@/utils/format";
import { validateNovelFile } from "@/utils/validate";

interface NovelUploadCardProps {
  file: File | null;
  novel: Novel | null;
  uploading: boolean;
  uploadFailed: boolean;
  parsing: boolean;
  uploadProgress: number | null;
  parseProgress: number | null;
  onFile: (file: File) => void;
}

export const NovelUploadCard = ({
  file,
  novel,
  uploading,
  uploadFailed,
  parsing,
  uploadProgress,
  parseProgress,
  onFile,
}: NovelUploadCardProps) => {
  const { message } = App.useApp();
  const isParsing = parsing || novel?.parse_status === "PARSING";
  const uploadFiles: UploadFile[] = file
    ? [
        {
          uid: file.name,
          name: file.name,
          status: novel
            ? "done"
            : uploadFailed
              ? "error"
              : uploading
                ? "uploading"
                : "done",
          size: file.size,
          type: file.type,
        },
      ]
    : [];

  if (novel) {
    return (
      <div className="uploaded-novel-card">
        <div className="uploaded-novel-icon">
          <FileTextOutlined />
        </div>
        <div className="uploaded-novel-meta">
          <strong>{novel.filename}</strong>
          <span>
            {formatWordCount(novel.word_count)} · {novel.chapter_count} 章
          </span>
        </div>
        <div className="uploaded-novel-state">
          {isParsing ? (
            <>
              <Progress
                percent={Math.round(parseProgress ?? 0)}
                showInfo={false}
                size="small"
              />
              <span>正在解析章节 {Math.round(parseProgress ?? 0)}%</span>
            </>
          ) : novel.parse_status === "PARSED" ? (
            <Alert type="success" showIcon message="解析完成，可生成剧本" />
          ) : (
            <Alert type="info" showIcon message="文件已上传，等待解析" />
          )}
        </div>
      </div>
    );
  }

  return (
    <Upload.Dragger
      accept=".txt,.docx,.md"
      maxCount={1}
      fileList={uploadFiles}
      showUploadList={false}
      disabled={uploading}
      beforeUpload={(nextFile) => {
        const result = validateNovelFile(nextFile);
        if (!result.valid) {
          void message.error(result.message);
          return Upload.LIST_IGNORE;
        }
        onFile(nextFile);
        return false;
      }}
      className="novel-uploader"
    >
      <p className="ant-upload-drag-icon">
        <InboxOutlined />
      </p>
      <p className="ant-upload-text">
        {uploading ? "正在上传小说文件" : "拖拽小说文件到这里，或点击选择"}
      </p>
      <p className="ant-upload-hint">
        支持 TXT、DOCX、MD，单文件不超过 50MB。上传完成后点击下方按钮开始解析。
      </p>
      {uploadProgress !== null && (
        <Progress
          percent={Math.round(uploadProgress)}
          size="small"
          status={
            uploadFailed
              ? "exception"
              : uploadProgress === 100
                ? "success"
                : "active"
          }
        />
      )}
    </Upload.Dragger>
  );
};

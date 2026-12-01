import { Alert, Modal, Tag } from "antd";
import { LabelStatusTag } from "@/components/common/StatusTag";
import type { LabelStatus } from "@/interface/enums";
import { formatDuration } from "@/utils/format";

export interface PlayableVideo {
  title: string;
  url: string | null;
  thumbnail_url: string | null;
  duration_sec?: number | null;
  aspect_ratio: string;
  label_status: LabelStatus;
}

interface VideoPlayerDialogProps {
  video: PlayableVideo | null;
  open: boolean;
  onClose: () => void;
}

export const VideoPlayerDialog = ({
  video,
  open,
  onClose,
}: VideoPlayerDialogProps) => (
  <Modal
    title={video?.title}
    open={open}
    onCancel={onClose}
    footer={null}
    width={760}
    destroyOnHidden
    className="video-modal"
  >
    {video && (
      <div className="video-dialog-body">
        {video.url ? (
          <video
            className="video-player"
            src={video.url}
            poster={video.thumbnail_url ?? undefined}
            controls
            preload="metadata"
          />
        ) : (
          <Alert
            type="info"
            showIcon
            message="视频文件尚未就绪"
            description="播放地址由服务端在生成完成后提供。"
          />
        )}
        <div className="video-meta-row">
          <div>
            <span>本内容由 AI 生成</span>
          </div>
          <div className="video-meta-tags">
            <Tag>{video.aspect_ratio}</Tag>
            <Tag>
              {formatDuration(video.duration_sec ?? null)}
            </Tag>
            <LabelStatusTag status={video.label_status} />
          </div>
        </div>
      </div>
    )}
  </Modal>
);

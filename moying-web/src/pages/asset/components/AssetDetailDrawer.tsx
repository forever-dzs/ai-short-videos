import {
  ArrowRightOutlined,
  DeleteOutlined,
  PictureOutlined,
} from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Descriptions,
  Drawer,
  Image,
  List,
  Skeleton,
  Tag,
} from "antd";
import { useNavigate } from "react-router-dom";
import { getAssetReferences, getAssetVersions } from "@/api/asset";
import { AssetTypeTag } from "@/components/common";
import type { Asset } from "@/interface/asset";
import { formatDateTime } from "@/utils/format";

interface AssetDetailDrawerProps {
  asset: Asset | null;
  scriptTitle: string | null;
  open: boolean;
  deleting: boolean;
  onClose: () => void;
  onDelete: (asset: Asset) => void;
}

export const AssetDetailDrawer = ({
  asset,
  scriptTitle,
  open,
  deleting,
  onClose,
  onDelete,
}: AssetDetailDrawerProps) => {
  const navigate = useNavigate();
  const versionsQuery = useQuery({
    queryKey: ["asset-versions", asset?.id],
    queryFn: () => getAssetVersions(asset?.id as string),
    enabled: open && Boolean(asset),
  });
  const refsQuery = useQuery({
    queryKey: ["asset-references", asset?.id],
    queryFn: () => getAssetReferences(asset?.id as string),
    enabled: open && Boolean(asset),
  });

  return (
    <Drawer
      title={asset?.name}
      width={680}
      open={open}
      rootClassName="asset-detail-drawer"
      onClose={onClose}
      destroyOnHidden
      extra={
        asset && (
          <Button
            danger
            icon={<DeleteOutlined />}
            loading={deleting}
            onClick={() => onDelete(asset)}
          >
            删除图片
          </Button>
        )
      }
    >
      {asset && (
        <div className="drawer-stack">
          <div className="asset-detail-heading">
            <AssetTypeTag type={asset.asset_type} />
            <Tag color="blue">当前 v{asset.current_version}</Tag>
            <Tag>{asset.reference_count} 个分镜关联</Tag>
          </div>
          {asset.reference_count > 0 && (
            <Alert
              className="asset-reference-alert"
              type="warning"
              showIcon
              message="该资产已关联到镜头"
              description="删除图片会解除这些图片引用，但保留资产和分镜关联，之后仍可重新生成图片。"
            />
          )}
          <Descriptions column={2} size="small" bordered>
            <Descriptions.Item label="来源剧本" span={2}>
              {scriptTitle ?? <code>{asset.source_script_id}</code>}
            </Descriptions.Item>
            <Descriptions.Item label="当前版本">
              v{asset.current_version}
            </Descriptions.Item>
            <Descriptions.Item label="更新时间">
              {formatDateTime(asset.updated_at)}
            </Descriptions.Item>
            <Descriptions.Item label="资产 ID" span={2}>
              <code>{asset.id}</code>
            </Descriptions.Item>
          </Descriptions>
          <div>
            <h4 className="section-label">版本记录</h4>
            {versionsQuery.isLoading ? (
              <Skeleton active paragraph={{ rows: 3 }} />
            ) : (
              <div className="asset-version-list">
                <Image.PreviewGroup>
                  {versionsQuery.data?.map((version) => (
                    <div className="asset-version-row" key={version.id}>
                      {version.thumbnail_url ? (
                        <Image
                          className="asset-version-preview"
                          src={version.thumbnail_url}
                          preview={{ src: version.thumbnail_url }}
                        />
                      ) : (
                        <div className="asset-version-placeholder">
                          <PictureOutlined />
                          <span>
                            {version.media_object_id
                              ? "图片暂不可预览"
                              : "未生成图片"}
                          </span>
                        </div>
                      )}
                      <div>
                        <strong>v{version.version}</strong>
                        <p>{version.prompt}</p>
                        <span>
                          {version.width} × {version.height} ·{" "}
                          {formatDateTime(version.created_at)}
                        </span>
                      </div>
                    </div>
                  ))}
                </Image.PreviewGroup>
              </div>
            )}
          </div>
          <div>
            <h4 className="section-label">分镜关联</h4>
            {refsQuery.data?.length ? (
              <List
                size="small"
                dataSource={refsQuery.data}
                renderItem={(ref) => (
                  <List.Item
                    actions={[
                      <Button
                        key="open"
                        type="link"
                        size="small"
                        icon={<ArrowRightOutlined />}
                        onClick={() =>
                          navigate(`/episodes/${ref.episode_id}/storyboard`)
                        }
                      >
                        查看分镜
                      </Button>,
                    ]}
                  >
                    <span>
                      第 {String(ref.episode_no).padStart(2, "0")} 集 · 镜头{" "}
                      {String(ref.shot_no).padStart(2, "0")}
                    </span>
                    <code>{ref.asset_version_id}</code>
                  </List.Item>
                )}
              />
            ) : (
              <span className="muted-text">暂无分镜关联</span>
            )}
          </div>
        </div>
      )}
    </Drawer>
  );
};

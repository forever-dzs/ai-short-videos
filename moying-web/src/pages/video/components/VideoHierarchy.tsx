import { MergeCellsOutlined } from "@ant-design/icons";
import { Button, Checkbox, Tag, Tooltip } from "antd";
import type { Episode } from "@/interface/episode";
import type { Script } from "@/interface/script";
import type { VideoLibraryItem } from "@/interface/video";
import { composeCandidateSegments } from "@/pages/video/composeVideoSelection";
import { VideoCard } from "@/pages/video/components/VideoCard";

export interface VideoEpisodeGroup {
  episode: Episode;
  videos: VideoLibraryItem[];
}

export interface VideoScriptGroup {
  script: Script;
  episodes: VideoEpisodeGroup[];
}

interface VideoHierarchyProps {
  groups: VideoScriptGroup[];
  selectionMode: boolean;
  selectedIds: Set<string>;
  titleFor: (item: VideoLibraryItem) => string;
  aspectFor: (item: VideoLibraryItem) => string;
  thumbnailFor: (item: VideoLibraryItem) => string;
  onToggle: (id: string) => void;
  onToggleGroup: (ids: string[]) => void;
  onPlay: (item: VideoLibraryItem) => void;
  onCompose: (episode: Episode, items: VideoLibraryItem[]) => void;
}

export const VideoHierarchy = ({
  groups,
  selectionMode,
  selectedIds,
  titleFor,
  aspectFor,
  thumbnailFor,
  onToggle,
  onToggleGroup,
  onPlay,
  onCompose,
}: VideoHierarchyProps) => (
  <div className="video-hierarchy">
    {groups.map(({ script, episodes }) => {
      const scriptVideoIds = episodes.flatMap((group) =>
        group.videos.map((item) => item.data.id),
      );
      const allSelected =
        scriptVideoIds.length > 0 &&
        scriptVideoIds.every((id) => selectedIds.has(id));
      return (
        <section className="video-script-group" key={script.id}>
          <div className="video-script-head">
            <div>
              <span className="eyebrow">剧本</span>
              <h2>{script.title}</h2>
              <span>{scriptVideoIds.length} 个视频</span>
            </div>
            {selectionMode && (
              <label className="select-all-label">
                <Checkbox
                  checked={allSelected}
                  onChange={() => onToggleGroup(scriptVideoIds)}
                />
                全选本剧本
              </label>
            )}
          </div>
          {episodes.map(({ episode, videos }) => (
            <div className="video-episode-group" key={episode.id}>
              <div className="video-episode-head">
                <div>
                  <span>EP {String(episode.episode_no).padStart(2, "0")}</span>
                  <h3>{episode.title}</h3>
                  <Tag>{videos.length} 个视频</Tag>
                </div>
                {!selectionMode && (
                  <Tooltip
                    title={
                      composeCandidateSegments(videos).length > 0
                        ? "选择需要合成的视频片段"
                        : "当前剧集没有可合成的已标识片段"
                    }
                  >
                    <Button
                      size="small"
                      icon={<MergeCellsOutlined />}
                      disabled={composeCandidateSegments(videos).length === 0}
                      onClick={() => onCompose(episode, videos)}
                    >
                      合成视频
                    </Button>
                  </Tooltip>
                )}
              </div>
              <div className="video-grid">
                {videos.map((item) => (
                  <VideoCard
                    key={`${item.resource_type}-${item.data.id}`}
                    item={item}
                    title={titleFor(item)}
                    thumbnailUrl={thumbnailFor(item)}
                    aspectRatio={aspectFor(item)}
                    durationSec={
                      item.resource_type === "SEGMENT" ? item.data.duration_sec : null
                    }
                    selectionMode={selectionMode}
                    selected={selectedIds.has(item.data.id)}
                    onToggle={() => onToggle(item.data.id)}
                    onPlay={() => onPlay(item)}
                  />
                ))}
              </div>
            </div>
          ))}
        </section>
      );
    })}
  </div>
);

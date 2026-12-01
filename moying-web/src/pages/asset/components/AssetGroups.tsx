import { Checkbox } from "antd";
import type { Asset } from "@/interface/asset";
import type { Project } from "@/interface/project";
import { AssetCard } from "@/pages/asset/components/AssetCard";
import { AssetUploadCard } from "@/pages/asset/components/AssetUploadCard";

interface AssetGroupsProps {
  assets: Asset[];
  projects: Project[];
  selectionMode: boolean;
  selectedIds: Set<string>;
  disabledIds?: Set<string>;
  uploadDisabled?: boolean;
  onToggle: (id: string) => void;
  onToggleGroup: (ids: string[]) => void;
  onOpen: (asset: Asset) => void;
  onUpload?: (project: Project) => void;
}

export const AssetGroups = ({
  assets,
  projects,
  selectionMode,
  selectedIds,
  disabledIds,
  uploadDisabled = false,
  onToggle,
  onToggleGroup,
  onOpen,
  onUpload,
}: AssetGroupsProps) => {
  const groups = new Map<string, Asset[]>();
  assets.forEach((asset) => {
    const current = groups.get(asset.project_id) ?? [];
    current.push(asset);
    groups.set(asset.project_id, current);
  });
  const projectById = new Map(projects.map((project) => [project.id, project]));
  const orderedProjectIds = [
    ...projects.map((project) => project.id),
    ...assets
      .map((asset) => asset.project_id)
      .filter((projectId) => !projectById.has(projectId)),
  ].filter((projectId, index, items) => items.indexOf(projectId) === index);

  return (
    <div className="asset-groups">
      {orderedProjectIds.map((projectId) => {
        const groupAssets = groups.get(projectId) ?? [];
        const project = projectById.get(projectId);
        const ids = groupAssets.map((item) => item.id);
        const selectableIds = ids.filter((id) => !disabledIds?.has(id));
        const allSelected =
          selectableIds.length > 0 &&
          selectableIds.every((id) => selectedIds.has(id));
        return (
          <section className="asset-group" key={projectId}>
            <div className="asset-group-head">
              <div>
                <h3>{project?.name ?? projectId}</h3>
                <span>{groupAssets.length} 个资产</span>
              </div>
              {selectionMode && (
                <label className="select-all-label">
                  <Checkbox
                    checked={allSelected}
                    disabled={selectableIds.length === 0}
                    onChange={() => onToggleGroup(selectableIds)}
                  />
                  全选本组
                </label>
              )}
            </div>
            <div className="asset-grid">
              {groupAssets.map((asset) => (
                <AssetCard
                  key={asset.id}
                  asset={asset}
                  selectionMode={selectionMode}
                  selected={selectedIds.has(asset.id)}
                  disabled={disabledIds?.has(asset.id)}
                  onToggle={() => onToggle(asset.id)}
                  onOpen={() => onOpen(asset)}
                />
              ))}
              {onUpload && project && (
                <AssetUploadCard
                  disabled={uploadDisabled}
                  onClick={() => onUpload(project)}
                />
              )}
            </div>
          </section>
        );
      })}
    </div>
  );
};

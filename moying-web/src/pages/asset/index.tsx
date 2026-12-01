import {
  CloseCircleOutlined,
  DownloadOutlined,
  SearchOutlined,
} from "@ant-design/icons";
import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  App,
  Button,
  Input,
  Pagination,
  Segmented,
  Tag,
} from "antd";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  batchDeleteAssetImages,
  deleteAssetImage,
  uploadAssetImage,
} from "@/api/asset";
import { bindShotAssets, getShot } from "@/api/shot";
import { BatchToolbar } from "@/components/batch";
import { AsyncState, PageHeader } from "@/components/common";
import { useAssetExport } from "@/hooks/common/useAssetExport";
import { useAssetScriptTitles } from "@/hooks/common/useAssetScriptTitles";
import { useAssetsQuery } from "@/hooks/common/useAssetsQuery";
import { useDebounce } from "@/hooks/common/useDebounce";
import { useSelection } from "@/hooks/common/useSelection";
import type { Asset } from "@/interface/asset";
import type { AssetType } from "@/interface/enums";
import type { Project } from "@/interface/project";
import { AssetDetailDrawer } from "@/pages/asset/components/AssetDetailDrawer";
import { AssetGroups } from "@/pages/asset/components/AssetGroups";
import { AssetImageUploadDialog } from "@/pages/asset/components/AssetImageUploadDialog";
import {
  getAssetImageContentType,
  validateAssetImageFiles,
} from "@/pages/asset/assetImageUpload";
import { getErrorMessage } from "@/utils/errorCode";
import "@/pages/asset/asset.css";

interface UploadRequest {
  project: Project;
  files: File[];
  assetType: AssetType;
  name: string;
  description: string;
}

interface UploadResult {
  successCount: number;
  failureCount: number;
  firstError: string | null;
}

const AssetPage = () => {
  const { message, modal } = App.useApp();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const [assetType, setAssetType] = useState<AssetType | "ALL">("ALL");
  const [keyword, setKeyword] = useState("");
  const [page, setPage] = useState(1);
  const [selectedAsset, setSelectedAsset] = useState<Asset | null>(null);
  const [uploadProject, setUploadProject] = useState<Project | null>(null);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [referenceSelectedIds, setReferenceSelectedIds] = useState<Set<string>>(
    new Set(),
  );
  const debouncedKeyword = useDebounce(keyword);
  const selection = useSelection("ASSET");
  const shotId = searchParams.get("shot_id") ?? undefined;
  const scriptId = searchParams.get("script_id") ?? undefined;
  const referenceMode = searchParams.get("mode") === "reference";
  const returnTo = searchParams.get("return_to") ?? undefined;

  useEffect(() => {
    setReferenceSelectedIds(new Set());
    setPage(1);
    if (referenceMode) setUploadProject(null);
  }, [referenceMode, shotId]);
  useEffect(() => {
    setPage(1);
  }, [assetType, debouncedKeyword, scriptId]);

  const assetsQuery = useAssetsQuery({
    assetType,
    keyword: debouncedKeyword,
    shotId: referenceMode ? undefined : shotId,
    scriptId,
    page,
  });
  const sourceShotQuery = useQuery({
    queryKey: ["shot", shotId],
    queryFn: () => getShot(shotId as string),
    enabled: Boolean(shotId),
  });
  const {
    projects,
    projectsLoading,
    scriptTitles,
  } = useAssetScriptTitles();

  const assets = useMemo(
    () => assetsQuery.data?.items ?? [],
    [assetsQuery.data?.items],
  );
  const visibleAssets = useMemo(
    () =>
      referenceMode
        ? assets.filter((asset) => Boolean(asset.thumbnail_url))
        : assets,
    [assets, referenceMode],
  );
  const activeProjects = useMemo(
    () => projects.filter((project) => project.status === "ACTIVE"),
    [projects],
  );
  const groupProjects = useMemo(() => {
    if (referenceMode) {
      const projectId = sourceShotQuery.data?.shot.project_id;
      return activeProjects.filter((project) => project.id === projectId);
    }
    if (debouncedKeyword || assetType !== "ALL") {
      const projectIds = new Set(
        visibleAssets.map((asset) => asset.project_id),
      );
      return activeProjects.filter((project) => projectIds.has(project.id));
    }
    return activeProjects;
  }, [
    activeProjects,
    assetType,
    debouncedKeyword,
    referenceMode,
    sourceShotQuery.data?.shot.project_id,
    visibleAssets,
  ]);
  const boundAssetIds = useMemo(
    () =>
      new Set(
        (sourceShotQuery.data?.shot.assets ?? []).map(
          (asset) => asset.asset_id,
        ),
      ),
    [sourceShotQuery.data?.shot.assets],
  );
  const displayedSelectedIds = referenceMode
    ? new Set([...boundAssetIds, ...referenceSelectedIds])
    : selection.selectedSet;
  const invalidateAfterImageChange = () => {
    void queryClient.invalidateQueries({ queryKey: ["assets"] });
    void queryClient.invalidateQueries({ queryKey: ["asset-versions"] });
    void queryClient.invalidateQueries({ queryKey: ["projects"] });
    void queryClient.invalidateQueries({ queryKey: ["shot"] });
    void queryClient.invalidateQueries({ queryKey: ["shots"] });
  };
  const uploadMutation = useMutation({
    mutationFn: async ({
      project,
      files,
      assetType: nextAssetType,
      name,
      description,
    }: UploadRequest): Promise<UploadResult> => {
      const validationError = validateAssetImageFiles(files);
      if (validationError) throw new Error(validationError);
      let successCount = 0;
      let failureCount = 0;
      let firstError: string | null = null;
      setUploadProgress(0);

      for (const [index, file] of files.entries()) {
        const contentType = getAssetImageContentType(file);
        if (!contentType) {
          failureCount += 1;
          firstError ??= `${file.name} 格式不支持`;
          continue;
        }
        try {
          await uploadAssetImage(
            {
              project_id: project.id,
              source_script_id: null,
              asset_type: nextAssetType,
              name,
              description,
              metadata: { source: "USER_UPLOAD" },
              filename: file.name,
              content_type: contentType,
              size_bytes: file.size,
            },
            file,
            (percent) => {
              setUploadProgress(
                Math.round(((index + percent / 100) / files.length) * 100),
              );
            },
          );
          successCount += 1;
        } catch (error) {
          failureCount += 1;
          firstError ??= `${file.name}：${getErrorMessage(error)}`;
        }
        setUploadProgress(Math.round(((index + 1) / files.length) * 100));
      }
      return { successCount, failureCount, firstError };
    },
    onSuccess: (result) => {
      if (result.successCount > 0) {
        message.success(`已上传 ${result.successCount} 张资产图`);
      }
      if (result.failureCount > 0) {
        message.warning(
          `${result.failureCount} 张上传失败${
            result.firstError ? `：${result.firstError}` : ""
          }`,
        );
      }
      invalidateAfterImageChange();
      if (result.successCount > 0) setUploadProject(null);
    },
    onError: (error) => message.error(getErrorMessage(error)),
    onSettled: () => setUploadProgress(null),
  });
  const referenceMutation = useMutation({
    mutationFn: async () => {
      if (!shotId || !sourceShotQuery.data) {
        throw new Error("镜头信息尚未加载");
      }
      return bindShotAssets(shotId, {
        base_version: sourceShotQuery.data.version.version,
        asset_ids: [...referenceSelectedIds],
      });
    },
    onSuccess: (result) => {
      message.success(`已引用 ${referenceSelectedIds.size} 个资产`);
      void queryClient.invalidateQueries({ queryKey: ["shot", shotId] });
      void queryClient.invalidateQueries({
        queryKey: ["shots", result.shot.episode_id],
      });
      void queryClient.invalidateQueries({ queryKey: ["assets"] });
      const fallback = `/episodes/${result.shot.episode_id}/storyboard`;
      navigate(returnTo || fallback);
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });
  const batchMutation = useMutation({
    mutationFn: () => batchDeleteAssetImages(selection.selectedIds),
    onSuccess: (result) => {
      if (result.summary.rejected_count > 0) {
        message.warning(
          `图片删除完成：成功 ${result.summary.deleted_count}，失败 ${result.summary.rejected_count}`,
        );
      } else {
        message.success(
          `已删除 ${result.summary.deleted_count} 个资产图片，可在分镜中重新生成`,
        );
      }
      selection.exit();
      invalidateAfterImageChange();
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });
  const singleDeleteMutation = useMutation({
    mutationFn: (assetId: string) => deleteAssetImage(assetId),
    onSuccess: (result) => {
      if (result.status === "REJECTED") {
        message.error(result.message);
        return;
      }
      message.success("资产图片已删除，可在分镜中重新生成");
      setSelectedAsset(null);
      invalidateAfterImageChange();
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });
  const exportMutation = useAssetExport({
    asset_type: assetType === "ALL" ? undefined : assetType,
    keyword: debouncedKeyword || undefined,
    shot_id: shotId,
    script_id: scriptId,
  });

  const requestBatchDelete = () => {
    modal.confirm({
      title: `删除 ${selection.count} 个资产的图片？`,
      content:
        "只会删除图片文件并解除图片引用，资产和分镜关联会保留，后续仍可重新生成图片。",
      okText: "删除图片",
      okButtonProps: { danger: true },
      onOk: () => batchMutation.mutateAsync(),
    });
  };

  const toggleReferenceAsset = (assetId: string) => {
    if (boundAssetIds.has(assetId)) return;
    setReferenceSelectedIds((current) => {
      const next = new Set(current);
      if (next.has(assetId)) next.delete(assetId);
      else next.add(assetId);
      return next;
    });
  };

  const toggleReferenceGroup = (assetIds: string[]) => {
    setReferenceSelectedIds((current) => {
      const next = new Set(current);
      const allSelected =
        assetIds.length > 0 &&
        assetIds.every((assetId) => next.has(assetId));
      assetIds.forEach((assetId) => {
        if (allSelected) next.delete(assetId);
        else next.add(assetId);
      });
      return next;
    });
  };

  const clearSource = () => {
    if (referenceMode) {
      navigate(returnTo || "/assets");
      return;
    }
    const next = new URLSearchParams(searchParams);
    next.delete("shot_id");
    next.delete("script_id");
    setSearchParams(next);
    selection.exit();
  };

  const hasGroups = groupProjects.length > 0 || visibleAssets.length > 0;

  return (
    <div className="page-wrap">
      <PageHeader
        title={referenceMode ? "引用资产库" : "资产库"}
        description={
          referenceMode
            ? "选择当前剧本中尚未绑定到该镜头的资产，确认后会创建新的分镜版本。"
            : "角色、场景与道具按项目归档，镜头引用使用 asset_version_id 锁定实际版本。"
        }
        extra={
          referenceMode ? (
            <Button onClick={() => navigate(returnTo || "/assets")}>
              返回分镜
            </Button>
          ) : (
            <>
              <BatchToolbar
                active={selection.active}
                count={selection.count}
                deleteLabel="删除选中图片"
                loading={batchMutation.isPending}
                onEnter={selection.enter}
                onExit={selection.exit}
                onDelete={requestBatchDelete}
              />
              <Button
                icon={<DownloadOutlined />}
                loading={exportMutation.isPending}
                onClick={() => exportMutation.mutate()}
              >
                导出清单
              </Button>
            </>
          )
        }
      />
      <div className="filter-bar">
        <Segmented
          value={assetType}
          onChange={(value) => {
            setAssetType(value as AssetType | "ALL");
            setPage(1);
            selection.exit();
          }}
          options={[
            { value: "ALL", label: "全部" },
            { value: "CHARACTER", label: "角色" },
            { value: "SCENE", label: "场景" },
            { value: "PROP", label: "道具" },
          ]}
        />
        <Input
          allowClear
          prefix={<SearchOutlined />}
          placeholder="搜索资产名称或说明"
          value={keyword}
          onChange={(event) => {
            setKeyword(event.target.value);
            setPage(1);
            if (selection.active) selection.exit();
          }}
          className="search-input"
        />
        {shotId && (
          <Tag
            className="source-chip"
            closable={!referenceMode}
            closeIcon={<CloseCircleOutlined />}
            onClose={clearSource}
          >
            来源：
            {sourceShotQuery.data
              ? `镜头 ${sourceShotQuery.data.shot.shot_no}`
              : "指定镜头"}
          </Tag>
        )}
        <span className="filter-count">
          共 {assetsQuery.data?.total ?? 0} 个资产
        </span>
      </div>
      <AsyncState
        loading={
          assetsQuery.isLoading ||
          projectsLoading ||
          (referenceMode && sourceShotQuery.isLoading)
        }
        error={
          assetsQuery.error ??
          (referenceMode ? sourceShotQuery.error : null)
        }
        empty={!hasGroups}
        emptyText="没有匹配的资产，换个筛选条件试试"
        onRetry={() => void assetsQuery.refetch()}
      >
        <AssetGroups
          assets={visibleAssets}
          projects={groupProjects}
          selectionMode={selection.active || referenceMode}
          selectedIds={displayedSelectedIds}
          disabledIds={referenceMode ? boundAssetIds : undefined}
          uploadDisabled={selection.active && !referenceMode}
          onToggle={
            referenceMode ? toggleReferenceAsset : selection.toggle
          }
          onToggleGroup={
            referenceMode ? toggleReferenceGroup : selection.toggleGroup
          }
          onOpen={setSelectedAsset}
          onUpload={referenceMode ? undefined : setUploadProject}
        />
      </AsyncState>
      {(assetsQuery.data?.total ?? 0) > 50 && (
        <Pagination
          className="library-pagination"
          current={page}
          pageSize={50}
          total={assetsQuery.data?.total ?? 0}
          showSizeChanger={false}
          showTotal={(total) => `共 ${total} 个资产`}
          onChange={(nextPage) => {
            setPage(nextPage);
            selection.exit();
          }}
        />
      )}
      {referenceMode && (
        <div className="reference-confirm-bar">
          <span>已选择 {referenceSelectedIds.size} 个未引用资产</span>
          <Button
            type="primary"
            disabled={
              referenceSelectedIds.size === 0 || !sourceShotQuery.data
            }
            loading={referenceMutation.isPending}
            onClick={() => referenceMutation.mutate()}
          >
            确定引用
          </Button>
        </div>
      )}
      <AssetImageUploadDialog
        open={Boolean(uploadProject)}
        project={uploadProject}
        uploading={uploadMutation.isPending}
        progress={uploadProgress}
        onClose={() => setUploadProject(null)}
        onUpload={async ({
          files,
          assetType: nextAssetType,
          name,
          description,
        }) => {
          if (!uploadProject) return;
          await uploadMutation
            .mutateAsync({
              project: uploadProject,
              files,
              assetType: nextAssetType,
              name,
              description,
            })
            .catch(() => undefined);
        }}
      />
      <AssetDetailDrawer
        asset={selectedAsset}
        scriptTitle={
          selectedAsset?.source_script_id
            ? (scriptTitles.get(selectedAsset.source_script_id) ?? null)
            : null
        }
        open={Boolean(selectedAsset)}
        deleting={singleDeleteMutation.isPending}
        onClose={() => setSelectedAsset(null)}
        onDelete={(asset) =>
          modal.confirm({
            title: `删除“${asset.name}”的资产图片？`,
            content:
              "只会删除图片文件并解除图片引用，资产和分镜关联会保留，后续仍可重新生成图片。",
            okText: "删除图片",
            okButtonProps: { danger: true },
            onOk: () => singleDeleteMutation.mutateAsync(asset.id),
          })
        }
      />
    </div>
  );
};

export default AssetPage;

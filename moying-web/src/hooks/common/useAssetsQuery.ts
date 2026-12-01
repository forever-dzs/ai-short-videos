import { useQuery } from "@tanstack/react-query";
import { getAssets } from "@/api/asset";
import type { AssetType } from "@/interface/enums";

export const useAssetsQuery = (params: {
  assetType: AssetType | "ALL";
  keyword: string;
  shotId?: string;
  scriptId?: string;
  page?: number;
}) =>
  useQuery({
    queryKey: ["assets", params],
    queryFn: () =>
      getAssets({
        asset_type:
          params.assetType === "ALL" ? undefined : params.assetType,
        keyword: params.keyword || undefined,
        shot_id: params.shotId,
        script_id: params.scriptId,
        has_image: true,
        page: params.page ?? 1,
        page_size: 50,
      }),
  });

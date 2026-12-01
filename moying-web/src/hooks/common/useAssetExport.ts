import { App } from "antd";
import { useMutation } from "@tanstack/react-query";
import { exportAssets } from "@/api/asset";
import type { AssetListParams } from "@/interface/asset";
import {
  getFilenameFromDisposition,
  triggerBlobDownload,
} from "@/utils/download";
import { getErrorMessage } from "@/utils/errorCode";

export const useAssetExport = (params: AssetListParams) => {
  const { message } = App.useApp();
  return useMutation({
    mutationFn: () => exportAssets(params),
    onSuccess: (result) => {
      const filename = getFilenameFromDisposition(
        result.content_disposition,
        "moying-assets.csv",
      );
      triggerBlobDownload(result.blob, filename);
      message.success("资产清单已导出");
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });
};

export const MAX_ASSET_IMAGE_COUNT = 5;
export const MAX_ASSET_IMAGE_SIZE_BYTES = 8 * 1024 * 1024;
export const ASSET_IMAGE_ACCEPT =
  ".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp";

export interface AssetImageCandidate {
  name: string;
  size: number;
  type: string;
}

const IMAGE_CONTENT_TYPES: Record<string, string> = {
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  webp: "image/webp",
};

const getExtension = (filename: string): string =>
  filename.includes(".")
    ? filename.slice(filename.lastIndexOf(".") + 1).toLowerCase()
    : "";

export const getAssetImageContentType = (
  file: AssetImageCandidate,
): string | null => {
  const extension = getExtension(file.name);
  const expected = IMAGE_CONTENT_TYPES[extension];
  if (!expected) return null;
  const declared = file.type.trim().toLowerCase();
  if (
    declared &&
    declared !== expected &&
    declared !== "image/jpg" &&
    declared !== "application/octet-stream"
  ) {
    return null;
  }
  return expected;
};

export const validateAssetImageFile = (
  file: AssetImageCandidate,
): string | null => {
  if (!getAssetImageContentType(file)) {
    return "仅支持 JPG、JPEG、PNG、WebP 图片，且格式需与文件扩展名一致";
  }
  if (file.size <= 0) return "图片文件不能为空";
  if (file.size > MAX_ASSET_IMAGE_SIZE_BYTES) return "每张图片不能超过 8MB";
  return null;
};

export const validateAssetImageFiles = (
  files: AssetImageCandidate[],
): string | null => {
  if (files.length === 0) return "请选择要上传的图片";
  if (files.length > MAX_ASSET_IMAGE_COUNT) {
    return `一次最多上传 ${MAX_ASSET_IMAGE_COUNT} 张图片`;
  }
  for (const [index, file] of files.entries()) {
    const error = validateAssetImageFile(file);
    if (error) return `第 ${index + 1} 张：${error}`;
  }
  return null;
};

export const formatFileSize = (size: number): string => {
  if (size < 1024 * 1024) return `${Math.max(1, Math.round(size / 1024))} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
};

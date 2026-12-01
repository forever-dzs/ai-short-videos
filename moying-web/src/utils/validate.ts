export interface ValidationResult {
  valid: boolean;
  message?: string;
}

export const validatePhone = (phone: string): ValidationResult => {
  const normalized = phone.replace(/[\s-]/g, "");
  if (!normalized) return { valid: false, message: "请输入手机号" };
  const valid = /^1[3-9]\d{9}$/.test(normalized);
  return valid
    ? { valid: true }
    : { valid: false, message: "请输入正确的手机号" };
};

export const validateNovelFile = (file: File): ValidationResult => {
  const extension = file.name.split(".").pop()?.toLowerCase();
  if (!extension || !["txt", "docx", "md"].includes(extension)) {
    return { valid: false, message: "仅支持 TXT、DOCX、MD 文件" };
  }
  if (file.size > 50 * 1024 * 1024) {
    return { valid: false, message: "文件大小不能超过 50MB" };
  }
  return { valid: true };
};

export const validateProjectName = (name: string): ValidationResult => {
  const length = name.trim().length;
  if (length < 1 || length > 60) {
    return { valid: false, message: "项目名称需为 1–60 个字符" };
  }
  return { valid: true };
};

export const validateEpisodeCount = (count: number): ValidationResult =>
  Number.isInteger(count) && count >= 1 && count <= 100
    ? { valid: true }
    : { valid: false, message: "集数需为 1–100 的整数" };

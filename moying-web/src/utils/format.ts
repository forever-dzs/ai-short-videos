import dayjs from "dayjs";
import type { CurrencyCost } from "@/interface/cost";

export const formatDuration = (seconds: number | null): string => {
  if (seconds === null || !Number.isFinite(seconds)) return "--";
  if (seconds < 60) return `${Math.round(seconds)}s`;
  const minutes = Math.floor(seconds / 60);
  const rest = Math.round(seconds % 60);
  return rest === 0 ? `${minutes}:00` : `${minutes}:${String(rest).padStart(2, "0")}`;
};

export const formatMoney = (amount: number | null, currency = "CNY"): string => {
  if (amount === null || !Number.isFinite(amount)) return "--";
  const symbol =
    currency === "CNY"
      ? "¥"
      : currency === "USD"
        ? "$"
        : currency === "EUR"
          ? "€"
          : currency;
  return `${symbol} ${amount.toFixed(2)}`;
};

export const formatCurrencyCosts = (
  costs: CurrencyCost[],
  separator = " · ",
): string => {
  if (costs.length === 0) return "--";
  return costs
    .map((cost) => `${cost.currency} ${formatMoney(cost.amount, cost.currency)}`)
    .join(separator);
};

export const deriveAspectRatio = (
  width: number,
  height: number,
): "9:16" | "16:9" | "1:1" | `${number}:${number}` => {
  const ratio = width / height;
  if (Math.abs(ratio - 9 / 16) < 0.02) return "9:16";
  if (Math.abs(ratio - 16 / 9) < 0.02) return "16:9";
  if (Math.abs(ratio - 1) < 0.02) return "1:1";
  return `${width}:${height}`;
};

export const formatDateTime = (value: string | null): string => {
  if (!value) return "--";
  return dayjs(value).format("MM-DD HH:mm");
};

export const formatNumber = (value: number): string =>
  new Intl.NumberFormat("zh-CN").format(value);

export const formatWordCount = (value: number): string => {
  if (value >= 10000) return `${(value / 10000).toFixed(1)} 万字`;
  return `${formatNumber(value)} 字`;
};

export const estimateShotCount = (
  targetDurationSec: number,
  shotDurationSec: number,
): number => {
  if (shotDurationSec <= 0) return 0;
  return Math.ceil(targetDurationSec / shotDurationSec);
};

export const getAssetPlaceholderTone = (index: number): number => index % 3;

import type { ReplacementHistoryItem } from "@/interface/replacement";

export interface ReplacementHistoryGroup {
  key: string;
  parent: ReplacementHistoryItem;
  children: ReplacementHistoryItem[];
}

export const groupReplacementHistory = (
  items: ReplacementHistoryItem[] | undefined,
): ReplacementHistoryGroup[] => {
  const rows = items ?? [];
  const ids = new Set(rows.map((item) => item.batch_id));
  const childrenByParent = new Map<string, ReplacementHistoryItem[]>();
  rows.forEach((item) => {
    if (!item.parent_batch_id || !ids.has(item.parent_batch_id)) return;
    const children = childrenByParent.get(item.parent_batch_id) ?? [];
    children.push(item);
    childrenByParent.set(item.parent_batch_id, children);
  });
  return rows
    .filter(
      (item) => !item.parent_batch_id || !ids.has(item.parent_batch_id),
    )
    .sort((left, right) => right.created_at.localeCompare(left.created_at))
    .map((parent) => ({
      key: parent.batch_id,
      parent,
      children: (childrenByParent.get(parent.batch_id) ?? []).sort(
        (left, right) => right.created_at.localeCompare(left.created_at),
      ),
    }));
};

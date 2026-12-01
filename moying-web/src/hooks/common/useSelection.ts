import { useMemo } from "react";
import type { ResourceType } from "@/interface/common";
import { useSelectionStore } from "@/stores/selectionStore";
import type { SelectionGroup } from "@/stores/selectionStore";

export const useSelection = (resourceType: ResourceType | SelectionGroup) => {
  const selectionMode = useSelectionStore((state) => state.selection_mode);
  const activeType = useSelectionStore((state) => state.resource_type);
  const selectedIds = useSelectionStore((state) => state.selected_ids);
  const enter = useSelectionStore((state) => state.enter);
  const exit = useSelectionStore((state) => state.exit);
  const toggle = useSelectionStore((state) => state.toggle);
  const selectMany = useSelectionStore((state) => state.selectMany);
  const clear = useSelectionStore((state) => state.clear);

  const active = selectionMode && activeType === resourceType;
  const selectedSet = useMemo(
    () => new Set(active ? selectedIds : []),
    [active, selectedIds],
  );

  return {
    active,
    selectedIds: active ? selectedIds : [],
    selectedSet,
    count: active ? selectedIds.length : 0,
    enter: () => enter(resourceType),
    exit,
    toggle,
    selectMany,
    clear,
    isAllSelected: (ids: string[]) =>
      ids.length > 0 && ids.every((id) => selectedSet.has(id)),
    toggleGroup: (ids: string[]) => {
      const allSelected = ids.length > 0 && ids.every((id) => selectedSet.has(id));
      selectMany(ids, !allSelected);
    },
  };
};

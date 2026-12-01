import { create } from "zustand";
import type { ResourceType } from "@/interface/common";

export type SelectionGroup = ResourceType | "VIDEO_LIBRARY";

interface SelectionState {
  selection_mode: boolean;
  resource_type: SelectionGroup | null;
  selected_ids: string[];
  enter: (resourceType: SelectionGroup) => void;
  exit: () => void;
  toggle: (id: string) => void;
  selectMany: (ids: string[], selected: boolean) => void;
  clear: () => void;
}

export const useSelectionStore = create<SelectionState>((set) => ({
  selection_mode: false,
  resource_type: null,
  selected_ids: [],
  enter: (resourceType) =>
    set({
      selection_mode: true,
      resource_type: resourceType,
      selected_ids: [],
    }),
  exit: () =>
    set({
      selection_mode: false,
      resource_type: null,
      selected_ids: [],
    }),
  toggle: (id) =>
    set((state) => ({
      selected_ids: state.selected_ids.includes(id)
        ? state.selected_ids.filter((item) => item !== id)
        : [...state.selected_ids, id],
    })),
  selectMany: (ids, selected) =>
    set((state) => {
      const next = new Set(state.selected_ids);
      ids.forEach((id) => {
        if (selected) next.add(id);
        else next.delete(id);
      });
      return { selected_ids: [...next] };
    }),
  clear: () => set({ selected_ids: [] }),
}));

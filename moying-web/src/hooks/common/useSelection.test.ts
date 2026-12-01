import { act, renderHook } from "@testing-library/react";
import { useSelection } from "@/hooks/common/useSelection";
import { useSelectionStore } from "@/stores/selectionStore";

describe("useSelection", () => {
  beforeEach(() => {
    useSelectionStore.getState().exit();
  });

  it("enters selection, toggles items, and exits with a clean state", () => {
    const { result } = renderHook(() => useSelection("ASSET"));

    act(() => result.current.enter());
    expect(result.current.active).toBe(true);

    act(() => result.current.toggle("asset-1"));
    expect(result.current.selectedIds).toEqual(["asset-1"]);

    act(() => result.current.toggleGroup(["asset-1", "asset-2"]));
    expect(new Set(result.current.selectedIds)).toEqual(
      new Set(["asset-1", "asset-2"]),
    );

    act(() => result.current.exit());
    expect(result.current.active).toBe(false);
    expect(result.current.count).toBe(0);
  });
});

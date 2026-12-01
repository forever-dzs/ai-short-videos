import { act, renderHook, waitFor } from "@testing-library/react";
import { useParamLock } from "@/hooks/common/useParamLock";

describe("useParamLock", () => {
  it("locks before a request and unlocks after a failure", async () => {
    const { result } = renderHook(() => useParamLock());

    await act(async () => {
      await expect(
        result.current.run(async () => {
          throw new Error("request failed");
        }),
      ).rejects.toThrow("request failed");
    });

    await waitFor(() => expect(result.current.locked).toBe(false));
  });

  it("keeps the lock while a request is running", async () => {
    const { result } = renderHook(() => useParamLock());
    let release: (() => void) | undefined;
    const pending = new Promise<void>((resolve) => {
      release = resolve;
    });

    act(() => {
      void result.current.run(async () => pending);
    });
    await waitFor(() => expect(result.current.locked).toBe(true));

    await act(async () => {
      release?.();
      await pending;
    });
    await waitFor(() => expect(result.current.locked).toBe(true));
  });
});

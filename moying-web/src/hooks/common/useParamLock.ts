import { useCallback, useState } from "react";

export const useParamLock = () => {
  const [locked, setLocked] = useState(false);

  const lock = useCallback(() => {
    setLocked(true);
  }, []);

  const unlock = useCallback(() => {
    setLocked(false);
  }, []);

  const run = useCallback(
    async <T,>(task: () => Promise<T>): Promise<T> => {
      lock();
      try {
        return await task();
      } catch (error) {
        unlock();
        throw error;
      }
    },
    [lock, unlock],
  );

  return { locked, lock, unlock, run };
};

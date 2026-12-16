import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { getJson } from "./api";

interface Answer<T> {
  data: T | undefined;
  failed: boolean;
}

export interface Polled<T> extends Answer<T> {
  refresh: () => Promise<void>;
}

// Reads a URL now and on every interval, leaving one out while the last read is still
// on its way. The old data stays until the new arrives.
export function usePolling<T>(url: string, intervalMs: number): Polled<T> {
  const [answer, setAnswer] = useState<Answer<T>>({
    data: undefined,
    failed: false,
  });

  const refresh = useCallback(async () => {
    try {
      const data = await getJson<T>(url);
      setAnswer({ data, failed: false });
    } catch {
      setAnswer((a) => ({ ...a, failed: true }));
    }
  }, [url]);

  useEffect(() => {
    let reading = false;
    const load = () => {
      if (reading) return;
      reading = true;
      void refresh().finally(() => {
        reading = false;
      });
    };
    load();
    const timer = setInterval(load, intervalMs);
    return () => {
      clearInterval(timer);
    };
  }, [refresh, intervalMs]);

  return { ...answer, refresh };
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener("hashchange", onChange);
  return () => {
    window.removeEventListener("hashchange", onChange);
  };
}

export function useHash(): string {
  return useSyncExternalStore(subscribe, () => window.location.hash);
}

import { useEffect, useState, useSyncExternalStore } from "react";
import { getJson } from "./api";

export interface Polled<T> {
  data: T | undefined;
  failed: boolean;
}

export function usePolling<T>(url: string, intervalMs: number): Polled<T> {
  const [polled, setPolled] = useState<Polled<T>>({
    data: undefined,
    failed: false,
  });

  useEffect(() => {
    let active = true;
    const load = () => {
      getJson<T>(url)
        .then((data) => {
          if (active) setPolled({ data, failed: false });
        })
        .catch(() => {
          if (active) setPolled((p) => ({ ...p, failed: true }));
        });
    };
    load();
    const timer = setInterval(load, intervalMs);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [url, intervalMs]);

  return polled;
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

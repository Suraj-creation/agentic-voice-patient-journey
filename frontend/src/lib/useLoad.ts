import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "@/api/client";

/** Fetch on mount (and when `deps` change); exposes loading, error and a manual reload. */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[], fallbackError = "Could not load this page.") {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const seq = useRef(0);

  const reload = useCallback(async () => {
    const mine = ++seq.current;
    setLoading(true);
    setError(null);
    try {
      const result = await fnRef.current();
      if (mine === seq.current) setData(result);
    } catch (err) {
      if (mine === seq.current) setError(err instanceof ApiError ? err.detail : fallbackError);
    } finally {
      if (mine === seq.current) setLoading(false);
    }
  }, [fallbackError]);

  useEffect(() => {
    void reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return { data, setData, loading, error, reload };
}

/** Message for a failed action. */
export function errorText(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.detail : fallback;
}

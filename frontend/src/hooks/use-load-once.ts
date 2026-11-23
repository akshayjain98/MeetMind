"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

export type LoadState<T> =
  | { status: "loading" }
  | { status: "error"; error: string }
  | { status: "ready"; data: T };

/**
 * Load data once per component instance.
 *
 * With Cache Components, routes you navigate away from stay mounted (hidden by <Activity>) and
 * their effects re-run when shown again. For editable forms, refetching on re-show would overwrite
 * unsaved edits, so this hook fetches only on first mount (a ref survives hide/show) and exposes
 * `reload` for explicit retries. There's deliberately no cancel-on-cleanup: hidden components stay
 * mounted, and StrictMode's double-invoke would otherwise drop the only request.
 */
export function useLoadOnce<T>(loader: () => Promise<T>): LoadState<T> & { reload: () => void } {
  const [state, setState] = useState<LoadState<T>>({ status: "loading" });
  const startedRef = useRef(false);
  const loaderRef = useRef(loader);
  useLayoutEffect(() => {
    loaderRef.current = loader;
  });

  const run = useCallback(() => {
    setState({ status: "loading" });
    loaderRef.current().then(
      (data) => setState({ status: "ready", data }),
      (err: unknown) =>
        setState({ status: "error", error: err instanceof Error ? err.message : String(err) }),
    );
  }, []);

  useEffect(() => {
    if (startedRef.current) return;
    startedRef.current = true;
    run();
  }, [run]);

  return { ...state, reload: run };
}

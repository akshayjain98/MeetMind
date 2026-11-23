"use client";

import { useEffect } from "react";

/**
 * Ask the browser to confirm before closing or reloading the tab while there are unsaved changes.
 * In-app navigation doesn't need a prompt: Cache Components keeps the form mounted (hidden), so
 * the draft is still there when you come back.
 */
export function useUnsavedChangesWarning(dirty: boolean) {
  useEffect(() => {
    if (!dirty) return;
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty]);
}

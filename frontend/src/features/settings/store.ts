"use client";

/**
 * The user's settings, shared by the Settings page and the live meeting (the mini window reads its
 * text size from here). Loaded once per page load; the Settings page publishes every change, so an
 * open meeting picks it up straight away.
 */
import { useEffect, useSyncExternalStore } from "react";

import { type CopilotSettings, type SettingsApi, DEFAULT_SETTINGS, createSettingsApi } from "./api";

let current: CopilotSettings | null = null;
let loading: Promise<void> | null = null;
const listeners = new Set<() => void>();

export function publishSettings(settings: CopilotSettings): void {
  current = settings;
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

const snapshot = () => current ?? DEFAULT_SETTINGS;
const serverSnapshot = () => DEFAULT_SETTINGS;

/** The current settings: the defaults until they've loaded (or if loading fails). */
export function useCopilotSettings(api?: SettingsApi): CopilotSettings {
  useEffect(() => {
    if (current || loading) return;
    loading = (api ?? createSettingsApi())
      .get()
      .then(publishSettings)
      .catch(() => {
        loading = null; // defaults meanwhile; try again next time
      });
  }, [api]);
  return useSyncExternalStore(subscribe, snapshot, serverSnapshot);
}

/** Tests only. */
export function resetSettingsStore(): void {
  current = null;
  loading = null;
  listeners.clear();
}

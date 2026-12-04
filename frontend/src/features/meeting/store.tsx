"use client";

import { type ReactNode, createContext, useContext, useEffect, useState } from "react";
import { useStore } from "zustand";
import { createStore } from "zustand/vanilla";

import { createWebAudioPipeline } from "./audio/pipeline";
import { createMeetingsApi, defaultWsBaseUrl } from "./api";
import {
  type ControllerDeps,
  INITIAL_SNAPSHOT,
  LiveMeetingController,
  type LiveMeetingSnapshot,
  type RedoLength,
  type StartOptions,
} from "./controller";
import type { AudioSourceName } from "./audio/frame";

export interface LiveMeetingState {
  snapshot: LiveMeetingSnapshot;
  start(options: StartOptions): Promise<void>;
  stop(): Promise<void>;
  restartSource(source: AudioSourceName): Promise<void>;
  cancelAnswer(answerId: string): void;
  answerNow(): void;
  ask(text: string): void;
  redoAnswer(answerId: string, length: RedoLength): void;
  dispose(): Promise<void>;
  isActive(): boolean;
}

export type LiveMeetingStore = ReturnType<typeof createLiveMeetingStore>;

export function createLiveMeetingStore(deps: ControllerDeps) {
  return createStore<LiveMeetingState>()((set) => {
    const controller = new LiveMeetingController(deps, (snapshot) => set({ snapshot }));
    return {
      snapshot: INITIAL_SNAPSHOT,
      start: (options) => controller.start(options),
      stop: () => controller.stop(),
      restartSource: (source) => controller.restartSource(source),
      cancelAnswer: (answerId) => controller.cancelAnswer(answerId),
      answerNow: () => controller.answerNow(),
      ask: (text) => controller.ask(text),
      redoAnswer: (answerId, length) => controller.redoAnswer(answerId, length),
      dispose: () => controller.dispose(),
      isActive: () => controller.isActive,
    };
  });
}

export function browserDeps(): ControllerDeps {
  return {
    api: createMeetingsApi(),
    devices: typeof navigator !== "undefined" ? navigator.mediaDevices : undefined,
    createPipeline: createWebAudioPipeline,
    openSocket: (url) => new WebSocket(url),
    wsBaseUrl: defaultWsBaseUrl,
    now: () => performance.now(),
    wallClock: () => Date.now(),
  };
}

const LiveMeetingContext = createContext<LiveMeetingStore | null>(null);

/**
 * Mounted in the authenticated layout, so it outlives page navigation: a live meeting keeps
 * capturing while the user looks at another screen. Logout does a full reload, which ends capture.
 */
export function LiveMeetingProvider({ children, store }: { children: ReactNode; store?: LiveMeetingStore }) {
  const [value] = useState(() => store ?? createLiveMeetingStore(browserDeps()));
  const active = useStore(value, (s) => s.isActive());

  useEffect(() => {
    if (!active) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [active]);

  return <LiveMeetingContext.Provider value={value}>{children}</LiveMeetingContext.Provider>;
}

export function useLiveMeeting<T>(selector: (state: LiveMeetingState) => T): T {
  const store = useContext(LiveMeetingContext);
  if (!store) throw new Error("useLiveMeeting must be used inside <LiveMeetingProvider>");
  return useStore(store, selector);
}

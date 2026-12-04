"use client";

/**
 * Always-on-top mini window (Document Picture-in-Picture, Chrome/Edge 116+). It floats above the
 * video call, so the answer can be read without switching tabs. React renders into it through a
 * portal, so it shares the live meeting state with the main page.
 */
import { useCallback, useEffect, useState, useSyncExternalStore } from "react";

interface DocumentPictureInPicture {
  requestWindow(options?: { width?: number; height?: number }): Promise<Window>;
  readonly window: Window | null;
}

declare global {
  interface Window {
    documentPictureInPicture?: DocumentPictureInPicture;
  }
}

export const MINI_WINDOW_SIZE = { width: 440, height: 560 } as const;

export function pipSupported(win: Window | undefined = typeof window === "undefined" ? undefined : window): boolean {
  return Boolean(win?.documentPictureInPicture);
}

/** Give the mini window the page's styles, theme and fonts. */
export function copyStyles(from: Document, to: Document): void {
  for (const sheet of Array.from(from.styleSheets)) {
    try {
      const style = to.createElement("style");
      style.textContent = Array.from(sheet.cssRules, (rule) => rule.cssText).join("\n");
      to.head.append(style);
    } catch {
      // Cross-origin sheet: its rules can't be read, so link it instead.
      if (sheet.href) {
        const link = to.createElement("link");
        link.rel = "stylesheet";
        link.href = sheet.href;
        to.head.append(link);
      }
    }
  }
  to.documentElement.className = from.documentElement.className;
  to.documentElement.style.colorScheme = from.documentElement.style.colorScheme;
  to.body.className = from.body.className;
  to.title = "MeetMind";
}

const noSubscribe = () => () => {};

export interface MiniWindow {
  supported: boolean;
  /** The open mini window, or null. */
  window: Window | null;
  /** Must run from a user gesture (a click or key press). */
  open(): Promise<void>;
  close(): void;
}

export function useMiniWindow(): MiniWindow {
  const [win, setWin] = useState<Window | null>(null);
  // Browser-only feature: false while server rendering, the real answer once hydrated.
  const supported = useSyncExternalStore(noSubscribe, pipSupported, () => false);

  const open = useCallback(async () => {
    const api = window.documentPictureInPicture;
    if (!api) return;
    if (api.window) {
      api.window.focus();
      return;
    }
    const pip = await api.requestWindow(MINI_WINDOW_SIZE);
    copyStyles(document, pip.document);
    pip.addEventListener("pagehide", () => setWin(null), { once: true });
    setWin(pip);
  }, []);

  const close = useCallback(() => {
    win?.close();
    setWin(null);
  }, [win]);

  // Keep the theme in step if it changes while the window is open.
  useEffect(() => {
    if (!win) return;
    const observer = new MutationObserver(() => {
      win.document.documentElement.className = document.documentElement.className;
    });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, [win]);

  return { supported, window: win, open, close };
}

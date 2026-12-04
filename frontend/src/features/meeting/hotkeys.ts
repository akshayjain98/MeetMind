"use client";

import { useEffect, useRef } from "react";

import type { RedoLength } from "./controller";

export interface MeetingHotkeyActions {
  answerNow(): void;
  /** Stop the answer being written, if any. */
  stop(): void;
  redo(length: RedoLength): void;
  /** Put the cursor in the quick-lookup box of this document (page or mini window). */
  focusAsk(doc: Document): void;
}

/**
 * Single keys, so they work without looking: A answer now, Esc stop, S shorter, L longer,
 * / type a quick lookup.
 */
export function hotkeyAction(event: KeyboardEvent, actions: MeetingHotkeyActions): (() => void) | null {
  if (event.defaultPrevented || event.repeat || event.metaKey || event.ctrlKey || event.altKey || isTyping(event.target)) return null;
  switch (event.key) {
    case "a":
    case "A":
      return actions.answerNow;
    case "Escape":
      return actions.stop;
    case "s":
    case "S":
      return () => actions.redo("shorter");
    case "l":
    case "L":
      return () => actions.redo("longer");
    case "/": {
      const doc = (event.target as Partial<Node> | null)?.ownerDocument ?? document;
      return () => actions.focusAsk(doc);
    }
    default:
      return null;
  }
}

function isTyping(target: EventTarget | null): boolean {
  // Not `instanceof HTMLElement`: elements in the mini window belong to another window's realm.
  const el = target as Partial<HTMLElement> | null;
  if (!el || typeof el.tagName !== "string") return false;
  return Boolean(el.isContentEditable) || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName);
}

/**
 * Live-meeting keyboard shortcuts, active while `enabled`, in the page and in the mini window
 * (`extraWindow`) when it's open: whichever has focus.
 */
export function useMeetingHotkeys(
  enabled: boolean,
  actions: MeetingHotkeyActions,
  extraWindow: Window | null = null,
): void {
  // Read the latest actions at key time, without re-subscribing on every render.
  const latest = useRef(actions);
  useEffect(() => {
    latest.current = actions;
  });

  useEffect(() => {
    if (!enabled) return;
    const onKeyDown = (event: KeyboardEvent) => {
      const action = hotkeyAction(event, latest.current);
      if (!action) return;
      event.preventDefault();
      action();
    };
    const targets = extraWindow ? [window, extraWindow] : [window];
    for (const target of targets) target.addEventListener("keydown", onKeyDown);
    return () => {
      for (const target of targets) target.removeEventListener("keydown", onKeyDown);
    };
  }, [enabled, extraWindow]);
}

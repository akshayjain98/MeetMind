"use client";

import { useEffect, useRef } from "react";

import type { RedoLength } from "./controller";

export interface MeetingHotkeyActions {
  answerNow(): void;
  /** Stop the answer being written, if any. */
  stop(): void;
  redo(length: RedoLength): void;
}

/** Single keys, so they work without looking: A answer now, Esc stop, S shorter, L longer. */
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
    default:
      return null;
  }
}

function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

/** Live-meeting keyboard shortcuts, active while `enabled`. */
export function useMeetingHotkeys(enabled: boolean, actions: MeetingHotkeyActions): void {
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
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [enabled]);
}

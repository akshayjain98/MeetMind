"use client";

import Link from "next/link";

import { useLiveMeeting } from "../store";
import { Elapsed } from "./elapsed";

/** Header badge while a meeting is running, so it's never forgotten on another screen. */
export function LiveIndicator() {
  const phase = useLiveMeeting((s) => s.snapshot.phase);
  const startedAt = useLiveMeeting((s) => s.snapshot.startedAt);
  if (phase !== "live" && phase !== "reconnecting" && phase !== "stopping") return null;
  return (
    <Link
      href="/meeting"
      className="text-destructive flex items-center gap-1.5 rounded-md px-2 py-1 text-sm font-medium"
      aria-label="Live meeting in progress"
    >
      <span className="size-2 animate-pulse rounded-full bg-current" aria-hidden />
      {phase === "reconnecting" ? "Reconnecting" : "Live"}
      {startedAt && (
        <span className="text-muted-foreground font-normal">
          <Elapsed since={startedAt} />
        </span>
      )}
    </Link>
  );
}

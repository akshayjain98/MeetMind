"use client";

import { ScrollTextIcon } from "lucide-react";
import { useEffect, useRef } from "react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

import { formatElapsed } from "./elapsed";
import { type SpeakerRole, type TranscriptState, transcriptLines } from "../transcript";

const SPEAKER: Record<SpeakerRole, string> = { interviewer: "Interviewer", user: "You", unknown: "Unknown" };

/** Stay pinned to the newest line unless the user has scrolled up to read. */
const STICK_THRESHOLD_PX = 48;

export function TranscriptPanel({ transcript }: { transcript: TranscriptState }) {
  const lines = transcriptLines(transcript);
  const scroller = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);

  // Re-pin whenever a line is added or the newest (partial) line grows.
  const lastText = lines.at(-1)?.text;
  useEffect(() => {
    const el = scroller.current;
    if (el && pinned.current) el.scrollTop = el.scrollHeight;
  }, [lines.length, lastText]);

  const speaking = (["tab", "microphone"] as const).filter((s) => transcript.speaking[s]);

  return (
    <Card className="flex min-h-0 flex-col">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <ScrollTextIcon className="size-4" aria-hidden /> Transcript
        </CardTitle>
      </CardHeader>
      <CardContent className="min-h-0 flex-1">
        <div
          ref={scroller}
          onScroll={(e) => {
            const el = e.currentTarget;
            pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < STICK_THRESHOLD_PX;
          }}
          className="h-80 overflow-y-auto pr-1 lg:h-[26rem]"
        >
          {lines.length === 0 ? (
            <p className="text-muted-foreground text-sm">Waiting for someone to speak…</p>
          ) : (
            <ol role="log" aria-live="polite" aria-label="Live transcript" className="grid gap-3">
              {lines.map((line) => (
                <li key={line.key} className="grid gap-0.5">
                  <div className="flex items-baseline gap-2 text-xs">
                    <span
                      className={cn(
                        "font-medium",
                        line.speakerRole === "interviewer" ? "text-sky-700 dark:text-sky-400" : "text-foreground",
                      )}
                    >
                      {SPEAKER[line.speakerRole]}
                    </span>
                    <span className="text-muted-foreground tabular-nums">{formatElapsed(line.startMs)}</span>
                  </div>
                  <p
                    className={cn(
                      "text-sm leading-relaxed",
                      line.kind === "partial" && "text-muted-foreground italic",
                    )}
                  >
                    {line.text}
                    {line.kind === "partial" && "…"}
                  </p>
                </li>
              ))}
            </ol>
          )}
        </div>
        <p className="text-muted-foreground mt-2 h-4 text-xs" aria-live="polite">
          {speaking.length > 0 &&
            `${speaking.map((s) => (s === "tab" ? "Interviewer" : "You")).join(" and ")} speaking…`}
        </p>
      </CardContent>
    </Card>
  );
}

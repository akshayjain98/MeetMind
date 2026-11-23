"use client";

import { HeadphonesIcon, MicIcon, MonitorUpIcon, RotateCcwIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

import type { AudioSourceName } from "../audio/frame";
import type { SourceView } from "../controller";
import { LevelMeter } from "./level-meter";

const META: Record<AudioSourceName, { title: string; role: string; restart: string }> = {
  microphone: { title: "Microphone", role: "You", restart: "Retry microphone" },
  tab: { title: "Meeting audio", role: "Interviewer", restart: "Reshare tab audio" },
};

const STATUS: Record<SourceView["status"], { label: string; variant: "secondary" | "outline" | "destructive" }> = {
  off: { label: "Off", variant: "outline" },
  starting: { label: "Starting…", variant: "outline" },
  active: { label: "Live", variant: "secondary" },
  muted: { label: "Muted", variant: "outline" },
  ended: { label: "Stopped", variant: "destructive" },
  error: { label: "Error", variant: "destructive" },
};

export function SourceCard({
  source,
  view,
  onRestart,
}: {
  source: AudioSourceName;
  view: SourceView;
  onRestart: () => void;
}) {
  const meta = META[source];
  const status = STATUS[view.status];
  const Icon = source === "microphone" ? MicIcon : MonitorUpIcon;
  const server = view.server;
  return (
    <section aria-label={meta.title} className="grid gap-2 rounded-lg border p-3">
      <div className="flex items-center gap-2">
        <Icon className="text-muted-foreground size-4" aria-hidden />
        <span className="text-sm font-medium">{meta.title}</span>
        <span className="text-muted-foreground text-xs">· {meta.role}</span>
        <Badge variant={status.variant} className="ml-auto">
          {status.label}
        </Badge>
      </div>
      {view.enabled && <LevelMeter dbfs={view.levelDbfs} label={`${meta.title} level`} />}
      {view.enabled && (
        <p className="text-muted-foreground text-xs" aria-live="polite">
          {server?.receiving
            ? `Server receiving · ${server.seconds.toFixed(0)} s${server.gaps ? ` · ${server.gaps} gaps` : ""}`
            : view.status === "active"
              ? "Waiting for server…"
              : " "}
        </p>
      )}
      {view.error && <p className="text-destructive text-xs">{view.error}</p>}
      {(view.status === "ended" || view.status === "error") && view.enabled && (
        <Button variant="outline" size="sm" onClick={onRestart}>
          <RotateCcwIcon aria-hidden /> {meta.restart}
        </Button>
      )}
      {source === "microphone" && view.enabled && (
        <p className="text-muted-foreground flex items-center gap-1 text-xs">
          <HeadphonesIcon className="size-3" aria-hidden /> Use headphones so the interviewer isn&apos;t
          picked up twice.
        </p>
      )}
    </section>
  );
}

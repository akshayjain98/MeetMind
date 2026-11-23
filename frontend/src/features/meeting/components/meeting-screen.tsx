"use client";

import { CircleStopIcon, MessageSquareQuoteIcon, ScrollTextIcon } from "lucide-react";

import { PageHeader } from "@/components/common/load-states";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

import { useLiveMeeting } from "../store";
import { Elapsed } from "./elapsed";
import { MeetingSetup } from "./meeting-setup";
import { SourceCard } from "./source-card";

export function MeetingScreen() {
  const snapshot = useLiveMeeting((s) => s.snapshot);
  const start = useLiveMeeting((s) => s.start);
  const stop = useLiveMeeting((s) => s.stop);
  const restartSource = useLiveMeeting((s) => s.restartSource);
  const { phase } = snapshot;
  const inMeeting = phase === "live" || phase === "reconnecting" || phase === "stopping";

  if (!inMeeting) {
    return (
      <div className="grid gap-6">
        <PageHeader title="Live meeting" description="Listen to the interview and get answer suggestions." />
        {phase === "failed" && snapshot.error && (
          <Alert variant="destructive">
            <AlertTitle>Couldn&apos;t start or continue the meeting</AlertTitle>
            <AlertDescription>{snapshot.error}</AlertDescription>
          </Alert>
        )}
        {phase === "ended" && (
          <Alert>
            <AlertTitle>Meeting ended</AlertTitle>
            <AlertDescription>
              {snapshot.meeting?.title ?? "Your meeting"} has been saved. You can start another one below.
            </AlertDescription>
          </Alert>
        )}
        <MeetingSetup starting={phase === "starting"} onStart={(o) => void start(o)} />
      </div>
    );
  }

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <div className="min-w-0">
          <h1 className="truncate text-xl font-semibold tracking-tight">
            {snapshot.meeting?.title ?? "Live meeting"}
          </h1>
          <p className="text-muted-foreground text-sm">{snapshot.projectName}</p>
        </div>
        <div className="ml-auto flex items-center gap-3">
          {phase === "reconnecting" ? (
            <Badge variant="outline">Reconnecting…</Badge>
          ) : (
            <Badge variant="destructive" className="gap-1.5">
              <span className="size-2 animate-pulse rounded-full bg-current" aria-hidden /> Live
            </Badge>
          )}
          {snapshot.startedAt && (
            <span className="text-muted-foreground text-sm">
              <Elapsed since={snapshot.startedAt} />
            </span>
          )}
          <Button variant="destructive" disabled={phase === "stopping"} onClick={() => void stop()}>
            <CircleStopIcon aria-hidden /> {phase === "stopping" ? "Ending…" : "End meeting"}
          </Button>
        </div>
      </div>

      {snapshot.error && phase !== "stopping" && (
        <Alert variant="destructive">
          <AlertDescription>{snapshot.error}</AlertDescription>
        </Alert>
      )}

      {/* Answers get the most space; the transcript and sources sit alongside. */}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <Card className="min-h-[24rem]">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <MessageSquareQuoteIcon className="size-4" aria-hidden /> Suggested answers
            </CardTitle>
          </CardHeader>
          <CardContent className="text-muted-foreground text-sm">
            Answers will appear here when the interviewer asks about your project (Milestone 8).
          </CardContent>
        </Card>

        <div className="grid content-start gap-4">
          <div className="grid gap-3">
            <SourceCard source="tab" view={snapshot.sources.tab} onRestart={() => void restartSource("tab")} />
            <SourceCard
              source="microphone"
              view={snapshot.sources.microphone}
              onRestart={() => void restartSource("microphone")}
            />
          </div>
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <ScrollTextIcon className="size-4" aria-hidden /> Transcript
              </CardTitle>
            </CardHeader>
            <CardContent className="text-muted-foreground text-sm">
              The live transcript will stream here (Milestone 7).
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

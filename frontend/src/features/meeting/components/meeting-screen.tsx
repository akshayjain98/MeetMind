"use client";

import { CircleStopIcon, PictureInPicture2Icon } from "lucide-react";
import { useEffect } from "react";
import { createPortal } from "react-dom";

import Link from "next/link";

import { PageHeader } from "@/components/common/load-states";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useCopilotSettings } from "@/features/settings/store";

import { latestSpoken, stoppable } from "../answers";
import { useMeetingHotkeys } from "../hotkeys";
import { useMiniWindow } from "../pip";
import { useLiveMeeting } from "../store";
import { AnswersPanel } from "./answers-panel";
import { focusAskInput } from "./ask-box";
import { Elapsed } from "./elapsed";
import { LiveStatus } from "./live-status";
import { MeetingSetup } from "./meeting-setup";
import { MiniAnswerView } from "./mini-answer-view";
import { SourceCard } from "./source-card";
import { TranscriptPanel } from "./transcript-panel";

export function MeetingScreen() {
  const snapshot = useLiveMeeting((s) => s.snapshot);
  const start = useLiveMeeting((s) => s.start);
  const stop = useLiveMeeting((s) => s.stop);
  const restartSource = useLiveMeeting((s) => s.restartSource);
  const cancelAnswer = useLiveMeeting((s) => s.cancelAnswer);
  const answerNow = useLiveMeeting((s) => s.answerNow);
  const redoAnswer = useLiveMeeting((s) => s.redoAnswer);
  const ask = useLiveMeeting((s) => s.ask);
  const { phase } = snapshot;
  const inMeeting =
    phase === "live" || phase === "reconnecting" || phase === "stopping";

  const settings = useCopilotSettings();
  const mini = useMiniWindow();
  const { close: closeMini } = mini;
  // The mini window belongs to the meeting: it goes when the meeting does.
  useEffect(() => {
    if (!inMeeting) closeMini();
  }, [inMeeting, closeMini]);

  const spoken = latestSpoken(snapshot.answers);
  const toStop = stoppable(snapshot.answers);
  useMeetingHotkeys(
    phase === "live",
    {
      answerNow,
      stop: () => {
        if (toStop) cancelAnswer(toStop.id);
      },
      redo: (length) => {
        // A lookup has no spoken length to change.
        if (spoken && spoken.status !== "streaming") redoAnswer(spoken.id, length);
      },
      focusAsk: focusAskInput,
    },
    mini.window,
  );

  if (!inMeeting) {
    return (
      <div className="grid gap-6">
        <PageHeader
          title="Live meeting"
          description="Listen to the interview and get answer suggestions."
        />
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
              {snapshot.meeting?.title ?? "Your meeting"} has been saved.{" "}
              {snapshot.meeting && (
                <Link
                  className="underline"
                  href={`/answers/${snapshot.meeting.id}`}
                >
                  Review its answers
                </Link>
              )}
            </AlertDescription>
          </Alert>
        )}
        <MeetingSetup
          starting={phase === "starting"}
          onStart={(o) => void start(o)}
        />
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
          <p className="text-muted-foreground text-sm">
            {snapshot.projectName}
          </p>
        </div>
        <div className="ml-auto flex items-center gap-3">
          {phase === "reconnecting" ? (
            <Badge variant="outline">Reconnecting…</Badge>
          ) : (
            <Badge variant="destructive" className="gap-1.5">
              <span
                className="size-2 animate-pulse rounded-full bg-current"
                aria-hidden
              />{" "}
              Live
            </Badge>
          )}
          {snapshot.startedAt && (
            <span className="text-muted-foreground text-sm">
              <Elapsed since={snapshot.startedAt} />
            </span>
          )}
          {mini.supported && (
            <Button
              variant={mini.window ? "outline" : "default"}
              onClick={() => (mini.window ? mini.close() : void mini.open())}
              title="A small window that stays on top of your video call"
            >
              <PictureInPicture2Icon aria-hidden />{" "}
              {mini.window ? "Close mini window" : "Pop out answers"}
            </Button>
          )}
          <Button
            variant="destructive"
            disabled={phase === "stopping"}
            onClick={() => void stop()}
          >
            <CircleStopIcon aria-hidden />{" "}
            {phase === "stopping" ? "Ending…" : "End meeting"}
          </Button>
        </div>
      </div>

      {snapshot.error && phase !== "stopping" && (
        <Alert variant="destructive">
          <AlertDescription>{snapshot.error}</AlertDescription>
        </Alert>
      )}
      {snapshot.warning && (
        <Alert>
          <AlertDescription>{snapshot.warning}</AlertDescription>
        </Alert>
      )}

      {mini.window &&
        createPortal(
          <MiniAnswerView
            answers={snapshot.answers}
            transcript={snapshot.transcript}
            settings={settings}
            reconnecting={phase === "reconnecting"}
            onAnswerNow={answerNow}
            onCancel={cancelAnswer}
            onRedo={redoAnswer}
            onAsk={ask}
          />,
          mini.window.document.body,
        )}

      {mini.supported && !mini.window && (
        <Alert>
          <PictureInPicture2Icon aria-hidden />
          <AlertTitle>Tip: pop out the answers</AlertTitle>
          <AlertDescription>
            Click &ldquo;Pop out answers&rdquo; to get a small window that stays on top of your video call, so you
            can read answers without switching tabs.
          </AlertDescription>
        </Alert>
      )}

      <LiveStatus
        answers={snapshot.answers}
        transcript={snapshot.transcript}
        reconnecting={phase === "reconnecting"}
        showLiveWords={settings.show_live_words}
      />

      {/* Answers get the most space; the transcript and sources sit alongside. */}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <AnswersPanel
          answers={snapshot.answers}
          onCancel={cancelAnswer}
          onAnswerNow={phase === "live" || phase === "reconnecting" ? answerNow : undefined}
          onRedo={phase === "live" ? redoAnswer : undefined}
          onAsk={phase === "live" || phase === "reconnecting" ? ask : undefined}
          offline={phase === "reconnecting"}
        />

        <div className="grid content-start gap-4">
          <div className="grid gap-3">
            <SourceCard
              source="tab"
              view={snapshot.sources.tab}
              onRestart={() => void restartSource("tab")}
            />
            <SourceCard
              source="microphone"
              view={snapshot.sources.microphone}
              onRestart={() => void restartSource("microphone")}
            />
          </div>
          <TranscriptPanel transcript={snapshot.transcript} />
        </div>
      </div>
    </div>
  );
}

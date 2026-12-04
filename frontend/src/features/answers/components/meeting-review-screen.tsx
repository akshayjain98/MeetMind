"use client";

import Link from "next/link";
import { useMemo } from "react";

import { LoadError, LoadingBlock, PageHeader } from "@/components/common/load-states";
import { Button } from "@/components/ui/button";
import { type MeetingsApi, createMeetingsApi } from "@/features/meeting/api";
import { AnswerCard, formatSeconds, medianResponseMs } from "@/features/meeting/components/answer-card";
import { TranscriptPanel } from "@/features/meeting/components/transcript-panel";
import { EMPTY_TRANSCRIPT, mergeFinals } from "@/features/meeting/transcript";
import { useLoadOnce } from "@/hooks/use-load-once";

/** Render with `key={meetingId}` so switching meetings never reuses state. */
export function MeetingReviewScreen({ meetingId, api: injected }: { meetingId: string; api?: MeetingsApi }) {
  const api = useMemo(() => injected ?? createMeetingsApi(), [injected]);
  const state = useLoadOnce(async () => {
    const [meeting, answers, segments] = await Promise.all([
      api.get(meetingId),
      api.answers(meetingId),
      api.transcript(meetingId),
    ]);
    return { meeting, answers, transcript: mergeFinals(EMPTY_TRANSCRIPT, segments) };
  });

  if (state.status === "loading") return <LoadingBlock />;
  if (state.status === "error") {
    return state.error === "Meeting not found." ? (
      <PageHeader title="Meeting not found" />
    ) : (
      <LoadError message={state.error} onRetry={state.reload} />
    );
  }

  const { meeting, answers, transcript } = state.data;
  const median = medianResponseMs(answers);
  const count = `${answers.length} suggested answer${answers.length === 1 ? "" : "s"}`;
  const description = median == null ? count : `${count} · typically started ${formatSeconds(median)} after a question`;
  return (
    <div className="grid gap-6">
      <PageHeader title={meeting.title ?? "Untitled meeting"} description={description}>
        <Button variant="outline" asChild>
          <Link href="/answers">All meetings</Link>
        </Button>
      </PageHeader>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <section aria-label="Questions and answers" className="grid content-start gap-3">
          {answers.length === 0 ? (
            <p className="text-muted-foreground text-sm">No questions were detected in this meeting.</p>
          ) : (
            answers.map((a) => <AnswerCard key={a.id} answer={a} showTiming />)
          )}
        </section>
        <TranscriptPanel transcript={transcript} />
      </div>
    </div>
  );
}

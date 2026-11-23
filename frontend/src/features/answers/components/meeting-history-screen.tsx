"use client";

import { MessageSquareQuoteIcon, ScrollTextIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { LoadError, LoadingBlock, PageHeader } from "@/components/common/load-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { type MeetingSummary, type MeetingsApi, createMeetingsApi } from "@/features/meeting/api";

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

type State = { status: "loading" } | { status: "error"; error: string } | { status: "ready"; data: MeetingSummary[] };

/** Read-only list: refetches whenever it's shown, so a just-finished meeting appears. */
export function MeetingHistoryScreen({ api: injected }: { api?: MeetingsApi }) {
  const api = useMemo(() => injected ?? createMeetingsApi(), [injected]);
  const [state, setState] = useState<State>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    api.listAll().then(
      (data) => active && setState({ status: "ready", data }),
      (err: unknown) => active && setState({ status: "error", error: err instanceof Error ? err.message : String(err) }),
    );
    return () => {
      active = false;
    };
  }, [api, attempt]);

  return (
    <div className="grid gap-6">
      <PageHeader title="Suggested answers" description="Questions detected in your meetings and the answers suggested." />
      {state.status === "loading" && <LoadingBlock />}
      {state.status === "error" && <LoadError message={state.error} onRetry={() => setAttempt((n) => n + 1)} />}
      {state.status === "ready" && state.data.length === 0 && (
        <Card>
          <CardHeader>
            <CardTitle>No meetings yet</CardTitle>
            <CardDescription>Start a live meeting and the answers will be collected here.</CardDescription>
          </CardHeader>
          <div className="px-6 pb-6">
            <Button asChild>
              <Link href="/meeting">Start a meeting</Link>
            </Button>
          </div>
        </Card>
      )}
      {state.status === "ready" && state.data.length > 0 && (
        <ul className="grid gap-3" aria-label="Meetings">
          {state.data.map((m) => (
            <li key={m.id}>
              <Link href={`/answers/${m.id}`} className="block rounded-xl focus-visible:outline-2">
                <Card className="hover:border-foreground/30 transition-colors">
                  <CardHeader>
                    <CardTitle className="flex flex-wrap items-center gap-2">
                      {m.title ?? "Untitled meeting"}
                      {m.status === "live" && <Badge variant="destructive">Live</Badge>}
                    </CardTitle>
                    <CardDescription className="flex flex-wrap items-center gap-x-4 gap-y-1">
                      <span>{m.project_name}</span>
                      <span>{dateFormat.format(new Date(m.started_at ?? m.created_at))}</span>
                      <span className="flex items-center gap-1">
                        <MessageSquareQuoteIcon className="size-3.5" aria-hidden /> {plural(m.answer_count, "answer")}
                      </span>
                      <span className="flex items-center gap-1">
                        <ScrollTextIcon className="size-3.5" aria-hidden /> {plural(m.segment_count, "line")}
                      </span>
                    </CardDescription>
                  </CardHeader>
                </Card>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

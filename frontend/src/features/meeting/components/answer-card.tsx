"use client";

import { CircleAlertIcon, FileTextIcon, SquareIcon, TimerIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

import type { AnswerRead } from "../api";

const STATUS: Partial<Record<AnswerRead["status"], { label: string; variant: "outline" | "destructive" }>> = {
  cancelled: { label: "Stopped", variant: "outline" },
  failed: { label: "Failed", variant: "destructive" },
};

interface AnswerCardProps {
  answer: AnswerRead;
  prominent?: boolean;
  highlighted?: boolean;
  /** Show how long the answer took to start (meeting review, for tuning). */
  showTiming?: boolean;
  onCancel?: () => void;
}

export function formatSeconds(ms: number): string {
  return `${(ms / 1000).toFixed(1)} s`;
}

/** Median end-to-end response time (interviewer stops speaking → first word), if any were timed. */
export function medianResponseMs(answers: AnswerRead[]): number | null {
  const times = answers
    .map((a) => a.speech_to_first_token_ms)
    .filter((ms): ms is number => ms != null)
    .sort((a, b) => a - b);
  const mid = Math.floor(times.length / 2);
  const upper = times[mid];
  if (upper === undefined) return null;
  const lower = times[mid - 1];
  return times.length % 2 || lower === undefined ? upper : Math.round((lower + upper) / 2);
}

/** One question with its suggested answer. `prominent` is the large, glanceable live version. */
export function AnswerCard({
  answer,
  prominent = false,
  highlighted = false,
  showTiming = false,
  onCancel,
}: AnswerCardProps) {
  const streaming = answer.status === "streaming";
  const status = STATUS[answer.status];
  return (
    <article
      aria-label={`Answer to: ${answer.question_text}`}
      aria-busy={streaming}
      className={cn(
        "grid gap-3 rounded-lg border p-4 transition-shadow",
        prominent && "border-primary/30 bg-card",
        highlighted && "animate-answer-flash",
      )}
    >
      <div className="flex items-start gap-2">
        <p className="text-muted-foreground min-w-0 flex-1 text-sm">
          <span className="text-foreground font-medium">Q: </span>
          {answer.question_text}
          {answer.parent_answer_id && (
            <Badge variant="outline" className="ml-2 align-middle">
              Follow-up
            </Badge>
          )}
        </p>
        {status && <Badge variant={status.variant}>{status.label}</Badge>}
        {streaming && onCancel && (
          <Button variant="ghost" size="sm" onClick={onCancel} aria-label="Stop this answer">
            <SquareIcon aria-hidden /> Stop
          </Button>
        )}
      </div>

      <p
        className={cn(
          "whitespace-pre-line",
          prominent ? "text-xl leading-relaxed font-medium tracking-tight" : "text-sm leading-relaxed",
        )}
      >
        {answer.answer_text || (streaming ? "Thinking…" : "")}
        {streaming && answer.answer_text && (
          <span className="ml-0.5 inline-block h-5 w-0.5 animate-pulse bg-current align-middle" aria-hidden />
        )}
      </p>

      {answer.status === "failed" && answer.error_message && (
        <p className="text-destructive text-sm">{answer.error_message}</p>
      )}

      {answer.missing_information.length > 0 && (
        <div className="flex gap-2 rounded-md bg-amber-50 p-2 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-200">
          <CircleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
          <div>
            <p className="font-medium">Not in your profile or project notes:</p>
            <ul className="list-disc pl-4">
              {answer.missing_information.map((m) => (
                <li key={m}>{m}</li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {showTiming && answer.speech_to_first_token_ms != null && (
        <p
          className="text-muted-foreground flex items-center gap-1.5 text-xs"
          title={
            answer.first_token_ms != null
              ? `Writing the answer took ${formatSeconds(answer.first_token_ms)} of this; the rest was hearing, transcribing and recognising the question.`
              : undefined
          }
        >
          <TimerIcon className="size-3.5" aria-hidden />
          Started {formatSeconds(answer.speech_to_first_token_ms)} after the question ended
        </p>
      )}

      {answer.evidence.length > 0 && (
        <details className="text-sm">
          <summary className="text-muted-foreground cursor-pointer select-none">
            Based on {answer.evidence.length} source{answer.evidence.length === 1 ? "" : "s"}
          </summary>
          <ul className="mt-2 grid gap-2">
            {answer.evidence.map((e, i) => (
              <li key={String(e.knowledge_id ?? i)} className="flex gap-2">
                <FileTextIcon className="text-muted-foreground mt-0.5 size-4 shrink-0" aria-hidden />
                <div>
                  <p className="font-medium">{String(e.source ?? "Source")}</p>
                  <p className="text-muted-foreground line-clamp-3">{String(e.excerpt ?? "")}</p>
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}
    </article>
  );
}

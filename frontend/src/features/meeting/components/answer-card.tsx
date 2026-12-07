"use client";

import { CircleAlertIcon, FileTextIcon, MinusIcon, PlusIcon, SquareIcon, TimerIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

import type { AnswerRead } from "../api";
import { fillerFor, splitAnswer, splitLabel } from "../answer-format";
import type { RedoLength } from "../controller";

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
  /** Ask for the same answer again, shorter or longer (live only). */
  onRedo?: (length: RedoLength) => void;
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
  onRedo,
}: AnswerCardProps) {
  const streaming = answer.status === "streaming";
  const status = STATUS[answer.status];
  const typed = answer.origin === "typed";
  const { opener, sentences, points } = splitAnswer(answer.answer_text);
  const cursor = streaming && answer.answer_text && (
    <span className="ml-0.5 inline-block h-[1em] w-0.5 animate-pulse bg-current align-middle" aria-hidden />
  );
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
          <span className="text-foreground font-medium">{typed ? "You looked up: " : "Q: "}</span>
          {answer.question_text}
          {answer.parent_answer_id && (
            <Badge variant="outline" className="ml-2 align-middle">
              Follow-up
            </Badge>
          )}
          {answer.prepared_answer_id && (
            <Badge variant="secondary" className="ml-2 align-middle" title="Written before the interview: shown instantly">
              Prepared
            </Badge>
          )}
        </p>
        {status && <Badge variant={status.variant}>{status.label}</Badge>}
        {streaming && onCancel && (
          <Button variant="ghost" size="sm" onClick={onCancel} aria-label="Stop this answer" aria-keyshortcuts="Escape">
            <SquareIcon aria-hidden /> Stop {prominent && <Kbd>Esc</Kbd>}
          </Button>
        )}
      </div>

      {streaming && !answer.answer_text && typed ? (
        <p className="text-muted-foreground text-sm">Looking it up…</p>
      ) : streaming && !answer.answer_text ? (
        // Nothing to read yet: offer a natural line to say, so the pause doesn't show.
        <p className={cn("text-muted-foreground", prominent ? "text-lg" : "text-sm")}>
          {prominent ? (
            <>
              <span className="text-xs font-medium tracking-wide uppercase">Say while it loads: </span>
              <span className="italic">&ldquo;{fillerFor(answer.id)}&rdquo;</span>
            </>
          ) : (
            "Thinking…"
          )}
        </p>
      ) : (
        <div className="grid gap-2">
          {opener && (
            <p
              className={cn(
                prominent ? "text-2xl leading-snug font-semibold tracking-tight" : "text-sm leading-relaxed font-medium",
              )}
            >
              {opener}
              {sentences.length === 0 && points.length === 0 && cursor}
            </p>
          )}
          {sentences.map((sentence, i) => (
            <p key={i} className={cn(prominent ? "text-xl leading-snug" : "text-sm leading-relaxed")}>
              {sentence}
              {i === sentences.length - 1 && points.length === 0 && cursor}
            </p>
          ))}
          {points.length > 0 && (
            <ul
              aria-label="Talking points"
              className={cn("grid list-disc gap-1 pl-5", prominent ? "text-lg leading-snug" : "text-sm leading-relaxed")}
            >
              {points.map((point, i) => (
                <li key={i}>
                  <PointText point={point} />
                  {i === points.length - 1 && cursor}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {onRedo && !streaming && !typed && (
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => onRedo("shorter")} aria-keyshortcuts="S">
            <MinusIcon aria-hidden /> Shorter <Kbd>S</Kbd>
          </Button>
          <Button variant="outline" size="sm" onClick={() => onRedo("longer")} aria-keyshortcuts="L">
            <PlusIcon aria-hidden /> Longer <Kbd>L</Kbd>
          </Button>
        </div>
      )}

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

/** A keyboard shortcut hint inside a button. */
export function Kbd({ children }: { children: string }) {
  return (
    <kbd className="text-muted-foreground bg-muted rounded border px-1 font-mono text-[0.65rem] leading-4" aria-hidden>
      {children}
    </kbd>
  );
}

/** A talking point, with its outline label ("Trade-off:", "Result:") in bold. */
export function PointText({ point }: { point: string }) {
  const { label, text } = splitLabel(point);
  if (!label) return <>{point}</>;
  return (
    <>
      <span className="text-foreground font-semibold">{label}:</span> {text}
    </>
  );
}

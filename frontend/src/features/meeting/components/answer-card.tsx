"use client";

import { CircleAlertIcon, FileTextIcon, SquareIcon } from "lucide-react";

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
  onCancel?: () => void;
}

/** One question with its suggested answer. `prominent` is the large, glanceable live version. */
export function AnswerCard({ answer, prominent = false, highlighted = false, onCancel }: AnswerCardProps) {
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

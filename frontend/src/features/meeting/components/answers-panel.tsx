"use client";

import { MessageSquareQuoteIcon } from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

import type { AnswersState } from "../answers";
import { AnswerCard } from "./answer-card";

/** Latest answer big and readable at a glance; earlier ones stacked below. */
export function AnswersPanel({ answers, onCancel }: { answers: AnswersState; onCancel: (answerId: string) => void }) {
  // A repeated question flashes the earlier answer once (CSS animation). Re-keying the card
  // with the duplicate counter restarts the animation each time; no timers needed.
  const { highlightedId, highlightSeq } = answers;
  const key = (id: string) => (id === highlightedId ? `${id}-${highlightSeq}` : id);

  const items = [...answers.items].reverse(); // newest first
  const [latest, ...earlier] = items;

  return (
    <Card className="min-h-[24rem]">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <MessageSquareQuoteIcon className="size-4" aria-hidden /> Suggested answers
        </CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4" aria-live="polite">
        {!latest ? (
          <p className="text-muted-foreground text-sm">
            When the interviewer asks about you or your project, a suggested answer appears here.
          </p>
        ) : (
          <>
            <AnswerCard
              key={key(latest.id)}
              answer={latest}
              prominent
              highlighted={highlightedId === latest.id}
              onCancel={() => onCancel(latest.id)}
            />
            {earlier.length > 0 && (
              <section aria-label="Earlier answers" className="grid gap-3">
                <h3 className="text-muted-foreground text-xs font-medium tracking-wide uppercase">Earlier</h3>
                {earlier.map((a) => (
                  <AnswerCard key={key(a.id)} answer={a} highlighted={highlightedId === a.id} />
                ))}
              </section>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}

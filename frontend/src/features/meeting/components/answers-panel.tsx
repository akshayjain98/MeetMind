"use client";

import { MessageSquareQuoteIcon, ZapIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

import type { AnswersState } from "../answers";
import type { RedoLength } from "../controller";
import { AnswerCard, Kbd } from "./answer-card";
import { AskBox } from "./ask-box";

interface AnswersPanelProps {
  answers: AnswersState;
  onCancel: (answerId: string) => void;
  /** Answer the interviewer's latest turn now. */
  onAnswerNow?: () => void;
  onRedo?: (answerId: string, length: RedoLength) => void;
  /** A quick lookup typed during the meeting. */
  onAsk?: (text: string) => void;
  /** Reconnecting: requests can't be sent, so their controls are disabled. */
  offline?: boolean;
}

/** Latest answer big and readable at a glance; earlier ones stacked below. */
export function AnswersPanel({ answers, onCancel, onAnswerNow, onRedo, onAsk, offline = false }: AnswersPanelProps) {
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
        {onAnswerNow && (
          <CardAction>
            <Button
              variant="secondary"
              size="sm"
              onClick={onAnswerNow}
              disabled={offline}
              aria-keyshortcuts="A"
              title="Answer the interviewer's last question now, even if it wasn't picked up"
            >
              <ZapIcon aria-hidden /> Answer now <Kbd>A</Kbd>
            </Button>
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="grid gap-4" aria-live="polite">
        {onAsk && <AskBox onAsk={onAsk} disabled={offline} />}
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
              onRedo={onRedo && ((length) => onRedo(latest.id, length))}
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

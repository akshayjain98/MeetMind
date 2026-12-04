"use client";

import { ZapIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

import type { AnswersState } from "../answers";
import type { RedoLength } from "../controller";
import { AnswerCard, Kbd } from "./answer-card";
import { AskBox } from "./ask-box";

interface MiniAnswerViewProps {
  answers: AnswersState;
  reconnecting: boolean;
  onAnswerNow: () => void;
  onCancel: (answerId: string) => void;
  onRedo: (answerId: string, length: RedoLength) => void;
  onAsk: (text: string) => void;
}

/** What the always-on-top mini window shows: only the latest answer, and the controls. */
export function MiniAnswerView({
  answers,
  reconnecting,
  onAnswerNow,
  onCancel,
  onRedo,
  onAsk,
}: MiniAnswerViewProps) {
  const latest = answers.items.at(-1);
  const flash = latest && answers.highlightedId === latest.id;
  return (
    <main
      className="flex h-screen flex-col gap-3 p-3"
      aria-label="MeetMind mini window"
    >
      <div className="flex items-center gap-2">
        {reconnecting ? (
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
        <Button
          className="ml-auto"
          variant="secondary"
          size="sm"
          onClick={onAnswerNow}
          aria-keyshortcuts="A"
        >
          <ZapIcon aria-hidden /> Answer now <Kbd>A</Kbd>
        </Button>
      </div>
      <AskBox onAsk={onAsk} />
      <div className="min-h-0 flex-1 overflow-y-auto" aria-live="polite">
        {latest ? (
          <AnswerCard
            // Re-key on a repeated question so the flash animation replays.
            key={flash ? `${latest.id}-${answers.highlightSeq}` : latest.id}
            answer={latest}
            prominent
            highlighted={flash}
            onCancel={() => onCancel(latest.id)}
            onRedo={(length) => onRedo(latest.id, length)}
          />
        ) : (
          <p className="text-muted-foreground text-sm">
            Listening. Suggested answers appear here.
          </p>
        )}
      </div>
    </main>
  );
}

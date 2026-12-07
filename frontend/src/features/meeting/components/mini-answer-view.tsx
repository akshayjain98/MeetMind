"use client";

import { CircleAlertIcon, CircleHelpIcon, MinusIcon, PlusIcon, SquareIcon, XIcon, ZapIcon } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DEFAULT_SETTINGS, type CopilotSettings } from "@/features/settings/api";
import { cn } from "@/lib/utils";

import { type AnswersState, latestLookup, latestSpoken, stoppable } from "../answers";
import { fillerFor, splitAnswer } from "../answer-format";
import type { AnswerRead } from "../api";
import type { RedoLength } from "../controller";
import { EMPTY_TRANSCRIPT, type TranscriptState } from "../transcript";
import { Kbd, PointText } from "./answer-card";
import { AskBox } from "./ask-box";
import { LiveStatus } from "./live-status";

/** Remembers that the quick guide was dismissed, so it shows once per browser. */
export const GUIDE_SEEN_KEY = "meetmind.miniGuideSeen";

const TEXT = {
  normal: { opener: "text-xl", body: "text-base" },
  large: { opener: "text-2xl", body: "text-xl" },
  huge: { opener: "text-4xl", body: "text-3xl" },
} as const;

interface MiniAnswerViewProps {
  answers: AnswersState;
  transcript?: TranscriptState;
  settings?: Pick<CopilotSettings, "mini_text_size" | "show_live_words">;
  reconnecting: boolean;
  onAnswerNow: () => void;
  onCancel: (answerId: string) => void;
  onRedo: (answerId: string, length: RedoLength) => void;
  onAsk: (text: string) => void;
}

/**
 * What the always-on-top mini window shows. Made to be understood at a glance by someone using it
 * for the first time: what's happening now (top), the answer to read out (middle, large), and a
 * few labelled buttons (bottom).
 */
export function MiniAnswerView({
  answers,
  transcript = EMPTY_TRANSCRIPT,
  settings = DEFAULT_SETTINGS,
  reconnecting,
  onAnswerNow,
  onCancel,
  onRedo,
  onAsk,
}: MiniAnswerViewProps) {
  // The spoken answer stays the main one; a lookup typed meanwhile shows underneath it.
  const spoken = latestSpoken(answers);
  const lookup = latestLookup(answers);
  const main = spoken ?? lookup;
  const aside = spoken ? lookup : undefined;
  const flash = main && answers.highlightedId === main.id;
  const [guideOpen, setGuideOpen] = useState(() => !guideSeen());
  const toStop = stoppable(answers);
  const canRedo = spoken && spoken.status !== "streaming";

  function closeGuide() {
    setGuideOpen(false);
    try {
      localStorage.setItem(GUIDE_SEEN_KEY, "1");
    } catch {
      // Private mode or storage blocked: it just shows again next time.
    }
  }

  return (
    <main className="flex h-screen flex-col gap-3 p-3" aria-label="MeetMind mini window">
      <div className="flex items-start gap-2">
        <LiveStatus
          className="min-w-0 flex-1"
          answers={answers}
          transcript={transcript}
          reconnecting={reconnecting}
          showLiveWords={settings.show_live_words}
        />
        <Button
          variant="ghost"
          size="icon"
          onClick={() => (guideOpen ? closeGuide() : setGuideOpen(true))}
          aria-label={guideOpen ? "Hide the quick guide" : "How this window works"}
          aria-expanded={guideOpen}
        >
          <CircleHelpIcon aria-hidden />
        </Button>
      </div>

      {guideOpen && <QuickGuide onClose={closeGuide} />}

      <div className="min-h-0 flex-1 overflow-y-auto" aria-live="polite">
        {main ? (
          <div className="grid gap-3">
            <MiniAnswer
              // Re-key on a repeated question so the flash animation replays.
              key={flash ? `${main.id}-${answers.highlightSeq}` : main.id}
              answer={main}
              size={settings.mini_text_size}
              highlighted={Boolean(flash)}
            />
            {aside && (
              <section className="bg-muted/60 rounded-lg border p-2" aria-label="Your lookup">
                <MiniAnswer key={aside.id} answer={aside} size="normal" highlighted={false} />
              </section>
            )}
          </div>
        ) : (
          <p className="text-muted-foreground p-1 text-sm">Suggested answers appear here, ready to read out loud.</p>
        )}
      </div>

      <div className="grid gap-2 border-t pt-3">
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            onClick={onAnswerNow}
            // Nothing can be sent until the connection is back: don't swallow the request.
            disabled={reconnecting}
            aria-keyshortcuts="A"
            title="Answer what the interviewer just said, even if it wasn't picked up as a question"
          >
            <ZapIcon aria-hidden /> Answer now <Kbd>A</Kbd>
          </Button>
          {toStop && (
            <Button variant="outline" size="sm" onClick={() => onCancel(toStop.id)} aria-keyshortcuts="Escape">
              <SquareIcon aria-hidden /> Stop <Kbd>Esc</Kbd>
            </Button>
          )}
          {canRedo && (
            <>
              <Button
                variant="outline"
                size="sm"
                onClick={() => onRedo(spoken.id, "shorter")}
                aria-keyshortcuts="S"
              >
                <MinusIcon aria-hidden /> Shorter <Kbd>S</Kbd>
              </Button>
              <Button variant="outline" size="sm" onClick={() => onRedo(spoken.id, "longer")} aria-keyshortcuts="L">
                <PlusIcon aria-hidden /> Longer <Kbd>L</Kbd>
              </Button>
            </>
          )}
        </div>
        <AskBox onAsk={onAsk} disabled={reconnecting} />
      </div>
    </main>
  );
}

function guideSeen(): boolean {
  try {
    return localStorage.getItem(GUIDE_SEEN_KEY) === "1";
  } catch {
    return false;
  }
}

function QuickGuide({ onClose }: { onClose: () => void }) {
  return (
    <section aria-label="Quick guide" className="bg-card relative grid gap-2 rounded-lg border p-3 text-sm">
      <Button
        variant="ghost"
        size="icon"
        className="absolute top-1 right-1 size-7"
        onClick={onClose}
        aria-label="Close the guide"
      >
        <XIcon aria-hidden />
      </Button>
      <p className="font-semibold">How this window works</p>
      <ol className="grid list-decimal gap-1 pl-5">
        <li>Keep it on top of your video call. It stays there while you use other windows.</li>
        <li>When the interviewer asks something, your answer appears here. Read it out loud.</li>
        <li>
          Missed a question? Press <strong>Answer now</strong>.
        </li>
      </ol>
      <p className="text-muted-foreground">
        Keys: <Kbd>A</Kbd> answer now · <Kbd>S</Kbd> shorter · <Kbd>L</Kbd> longer · <Kbd>Esc</Kbd> stop ·{" "}
        <Kbd>/</Kbd> look up a fact
      </p>
      <Button size="sm" variant="secondary" className="justify-self-start" onClick={onClose}>
        Got it
      </Button>
    </section>
  );
}

/** The answer, laid out to read aloud: a bold first line, then one sentence (or point) per line. */
function MiniAnswer({
  answer,
  size,
  highlighted,
}: {
  answer: AnswerRead;
  size: CopilotSettings["mini_text_size"];
  highlighted: boolean;
}) {
  const typed = answer.origin === "typed";
  const streaming = answer.status === "streaming";
  const text = TEXT[size];
  const { opener, sentences, points } = splitAnswer(answer.answer_text);
  const lines = [...sentences, ...points];
  const cursor = streaming && answer.answer_text && (
    <span className="ml-0.5 inline-block h-[1em] w-0.5 animate-pulse bg-current align-middle" aria-hidden />
  );

  return (
    <article
      aria-label={`Answer to: ${answer.question_text}`}
      aria-busy={streaming}
      className={cn("grid gap-3 rounded-lg p-1", highlighted && "animate-answer-flash")}
    >
      <p className="text-muted-foreground text-sm">
        <span className="font-medium">{typed ? "You looked up: " : "They asked: "}</span>
        {answer.question_text}
      </p>

      {streaming && !answer.answer_text ? (
        typed ? (
          <p className="text-muted-foreground">Looking it up…</p>
        ) : (
          <p className={cn("text-muted-foreground leading-snug", text.body)}>
            <span className="block text-xs font-medium tracking-wide uppercase">Say this while it loads</span>
            <span className="italic">&ldquo;{fillerFor(answer.id)}&rdquo;</span>
          </p>
        )
      ) : (
        <div className="grid gap-2">
          {!typed && (
            <p className="text-primary text-xs font-semibold tracking-wide uppercase">
              {answer.status === "cancelled" ? "Stopped" : answer.status === "failed" ? "Failed" : "Say this"}
            </p>
          )}
          {opener && (
            <p className={cn("leading-snug font-semibold tracking-tight", text.opener)}>
              {opener}
              {lines.length === 0 && cursor}
            </p>
          )}
          {lines.map((line, i) => (
            <p key={i} className={cn("leading-snug", text.body)}>
              {i >= sentences.length && <span aria-hidden>• </span>}
              <PointText point={line} />
              {i === lines.length - 1 && cursor}
            </p>
          ))}
        </div>
      )}

      {answer.status === "failed" && answer.error_message && (
        <p className="text-destructive text-sm">{answer.error_message}</p>
      )}

      {answer.missing_information.length > 0 && (
        <p className="flex gap-2 rounded-md bg-amber-50 p-2 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-200">
          <CircleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
          <span>
            <span className="font-medium">Not in your notes: </span>
            {answer.missing_information.join("; ")}
          </span>
        </p>
      )}
    </article>
  );
}

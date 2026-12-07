"use client";

import { CheckIcon, EarIcon, LoaderCircleIcon, MegaphoneIcon, MessageCircleIcon, WifiOffIcon } from "lucide-react";
import type { ComponentType } from "react";

import { cn } from "@/lib/utils";

import { type AnswersState, latestSpoken } from "../answers";
import type { TranscriptState } from "../transcript";

export type LiveStep = "reconnecting" | "listening" | "hearing" | "thinking" | "speak" | "ready";

export interface LiveStatusView {
  step: LiveStep;
  title: string;
  hint: string;
}

/**
 * What is happening right now, in plain words: one step of
 * listening → hearing the question → writing the answer → read it out.
 */
export function liveStatus(answers: AnswersState, transcript: TranscriptState, reconnecting: boolean): LiveStatusView {
  // Typed lookups aren't read out, so they never change the step.
  const spoken = latestSpoken(answers);
  if (reconnecting) {
    return { step: "reconnecting", title: "Reconnecting…", hint: "Hold on, answers resume in a moment." };
  }
  if (spoken?.status === "streaming") {
    return spoken.answer_text
      ? { step: "speak", title: "Start reading this out loud", hint: "The rest is still being written." }
      : { step: "thinking", title: "Writing your answer…", hint: "Say the line below to buy a second." };
  }
  if (answers.thinking !== null) {
    return { step: "thinking", title: "Question heard, writing your answer…", hint: "Usually takes a second." };
  }
  if (transcript.speaking.tab) {
    return { step: "hearing", title: "Interviewer is talking…", hint: "Your answer starts when they pause." };
  }
  if (spoken?.status === "completed") {
    return { step: "ready", title: "Answer ready: read it out loud", hint: "Listening for the next question." };
  }
  return {
    step: "listening",
    title: "Listening for a question",
    hint: "When the interviewer asks something, your answer appears here.",
  };
}

/** The interviewer's words as they speak (or the turn being considered), if any. */
export function liveWords(answers: AnswersState, transcript: TranscriptState): string | null {
  const partials = Object.values(transcript.partials).filter((p) => p.speakerRole === "interviewer");
  const speaking = partials.sort((a, b) => b.startMs - a.startMs)[0];
  if (speaking?.text) return speaking.text;
  return answers.thinking;
}

const STEP_STYLE: Record<LiveStep, { icon: ComponentType<{ className?: string }>; className: string; spin?: boolean }> = {
  reconnecting: { icon: WifiOffIcon, className: "bg-amber-100 text-amber-950 dark:bg-amber-950 dark:text-amber-100" },
  listening: { icon: EarIcon, className: "bg-muted text-foreground" },
  hearing: { icon: MessageCircleIcon, className: "bg-sky-100 text-sky-950 dark:bg-sky-950 dark:text-sky-100" },
  thinking: {
    icon: LoaderCircleIcon,
    spin: true,
    className: "bg-violet-100 text-violet-950 dark:bg-violet-950 dark:text-violet-100",
  },
  speak: { icon: MegaphoneIcon, className: "bg-emerald-100 text-emerald-950 dark:bg-emerald-950 dark:text-emerald-100" },
  ready: { icon: CheckIcon, className: "bg-emerald-50 text-emerald-950 dark:bg-emerald-950/60 dark:text-emerald-100" },
};

interface LiveStatusProps {
  answers: AnswersState;
  transcript: TranscriptState;
  reconnecting: boolean;
  /** Show what the interviewer is saying, live. */
  showLiveWords?: boolean;
  className?: string;
}

/** A coloured strip saying what's happening now, with the interviewer's words as they speak. */
export function LiveStatus({ answers, transcript, reconnecting, showLiveWords = true, className }: LiveStatusProps) {
  const view = liveStatus(answers, transcript, reconnecting);
  const style = STEP_STYLE[view.step];
  const Icon = style.icon;
  const words = showLiveWords ? liveWords(answers, transcript) : null;
  return (
    <section
      aria-label="What's happening now"
      data-step={view.step}
      className={cn("grid gap-1 rounded-lg px-3 py-2 transition-colors", style.className, className)}
    >
      <p className="flex items-center gap-2 font-semibold" role="status">
        <Icon className={cn("size-4 shrink-0", style.spin && "animate-spin")} aria-hidden />
        {view.title}
      </p>
      {words && (view.step === "hearing" || view.step === "thinking") ? (
        <p className="line-clamp-2 text-sm italic opacity-90" aria-label="Interviewer's words">
          &ldquo;{words}&rdquo;
        </p>
      ) : (
        <p className="text-sm opacity-80">{view.hint}</p>
      )}
    </section>
  );
}

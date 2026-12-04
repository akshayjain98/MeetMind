"use client";

import { SearchIcon } from "lucide-react";
import { type FormEvent, useState } from "react";

import { Input } from "@/components/ui/input";

import { Kbd } from "./answer-card";

/** Marks the box the "/" hotkey focuses, in the page and in the mini window. */
export const ASK_INPUT_ATTR = "data-ask-input";

export function focusAskInput(doc: Document): void {
  doc.querySelector<HTMLInputElement>(`[${ASK_INPUT_ATTR}]`)?.focus();
}

/** Type a quick question mid-interview and get the fact from your notes, silently. */
export function AskBox({ onAsk, disabled = false }: { onAsk: (text: string) => void; disabled?: boolean }) {
  const [text, setText] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    const question = text.trim();
    if (question.length < 2) return;
    onAsk(question);
    setText("");
  }

  return (
    <form onSubmit={submit} className="relative" role="search" aria-label="Quick lookup">
      <SearchIcon className="text-muted-foreground pointer-events-none absolute top-2.5 left-2.5 size-4" aria-hidden />
      <Input
        {...{ [ASK_INPUT_ATTR]: "" }}
        aria-label="Look something up in your notes"
        aria-keyshortcuts="/"
        placeholder="Look up a fact, e.g. p99 latency? (Enter)"
        className="pr-10 pl-8"
        value={text}
        maxLength={500}
        disabled={disabled}
        onChange={(e) => setText(e.target.value)}
        // Esc leaves the box, so the single-key shortcuts work again.
        onKeyDown={(e) => {
          if (e.key === "Escape") e.currentTarget.blur();
        }}
      />
      <span className="absolute top-2 right-2">
        <Kbd>/</Kbd>
      </span>
    </form>
  );
}

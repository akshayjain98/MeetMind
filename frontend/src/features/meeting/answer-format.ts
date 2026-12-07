/** How a suggested answer is laid out for glancing at mid-conversation. */

export interface AnswerParts {
  /** The sentence to start saying straight away. */
  opener: string;
  /** A read-aloud answer: the sentences after the opener, one per line, in order. */
  sentences: string[];
  /** Talking points, in the order to say them. */
  points: string[];
}

const POINT_MARKER = /^\s*[-•*]\s+/;

/**
 * Splits an answer into its parts. Two shapes come from the model:
 * "opener\n- point\n- point" (talking points) and "opener\nsentence\nsentence" (a script to
 * read aloud). Works on partial text while the answer streams, and on older answers written as
 * one paragraph (all opener).
 */
export function splitAnswer(text: string): AnswerParts {
  let opener = "";
  const sentences: string[] = [];
  const points: string[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line || /^[-•*]$/.test(line)) continue; // blank, or a point that's still arriving
    if (POINT_MARKER.test(raw)) points.push(line.replace(POINT_MARKER, ""));
    else if (points.length > 0) points.push(line); // unmarked line after the points started: still a point
    else if (!opener) opener = line;
    else sentences.push(line);
  }
  return { opener, sentences, points };
}

export interface Point {
  /** An outline label ("Trade-off", "Situation"), shown in bold; null for a plain point. */
  label: string | null;
  text: string;
}

// A short capitalised lead-in followed by a colon. Text after the colon may still be streaming.
const LABEL = /^([A-Z][\w' -]{0,29}):(?:\s+(.*))?$/;
const MAX_LABEL_WORDS = 4;

/** Splits "Trade-off: more writes" into its label and text. */
export function splitLabel(point: string): Point {
  const match = LABEL.exec(point);
  const label = match?.[1]?.trim();
  if (!match || !label || label.split(/\s+/).length > MAX_LABEL_WORDS) return { label: null, text: point };
  return { label, text: match[2] ?? "" };
}

/** Natural lines to say while the answer is being written, so a pause doesn't feel like one. */
export const FILLERS = [
  "Good question. Let me think about how we approached that.",
  "Sure, let me give you a bit of context first.",
  "Right, let me walk you through it.",
  "That's a good one. So, on that project…",
  "Yes, so the way we handled that was…",
] as const;

/** A filler line, stable for one answer so it doesn't change while you're reading it. */
export function fillerFor(answerId: string): string {
  let hash = 0;
  for (const char of answerId) hash = (hash * 31 + char.charCodeAt(0)) | 0;
  return FILLERS[Math.abs(hash) % FILLERS.length]!;
}

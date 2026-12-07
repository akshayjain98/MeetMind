/** Live suggested-answer state, updated from socket events. */
import type { AnswerRead } from "./api";

export interface AnswersState {
  items: AnswerRead[]; // oldest first
  /** Answer to flash because the interviewer repeated its question. */
  highlightedId: string | null;
  /** Bumped on every duplicate, so the same answer can flash again. */
  highlightSeq: number;
  /**
   * What the interviewer just said, while the copilot decides whether it's a question and starts
   * the answer. Null when it isn't working on anything.
   */
  thinking: string | null;
}

export const EMPTY_ANSWERS: AnswersState = { items: [], highlightedId: null, highlightSeq: 0, thinking: null };

export type AnswerEvent =
  | { type: "answer_started"; answer: AnswerRead }
  | { type: "answer_delta"; answer_id: string; text: string }
  | { type: "answer_completed" | "answer_cancelled" | "answer_failed"; answer: AnswerRead }
  | { type: "question_duplicate"; answer_id: string; question: string }
  | { type: "copilot_state"; state: "thinking"; turn: string }
  | { type: "copilot_state"; state: "idle" };

function upsert(items: AnswerRead[], answer: AnswerRead): AnswerRead[] {
  const index = items.findIndex((a) => a.id === answer.id);
  if (index === -1) return [...items, answer].sort((a, b) => a.created_at.localeCompare(b.created_at));
  const copy = [...items];
  copy[index] = answer;
  return copy;
}

export function applyAnswerEvent(state: AnswersState, event: AnswerEvent): AnswersState {
  switch (event.type) {
    case "copilot_state":
      return { ...state, thinking: event.state === "thinking" ? event.turn : null };
    case "answer_started":
    case "answer_completed":
      // An answer (generated, or a prepared one served whole) ends the wait for one.
      return { ...state, items: upsert(state.items, event.answer), thinking: null };
    case "answer_cancelled":
    case "answer_failed":
      return { ...state, items: upsert(state.items, event.answer) };
    case "answer_delta":
      return {
        ...state,
        items: state.items.map((a) =>
          a.id === event.answer_id ? { ...a, answer_text: a.answer_text + event.text } : a,
        ),
      };
    case "question_duplicate":
      return { ...state, highlightedId: event.answer_id, highlightSeq: state.highlightSeq + 1, thinking: null };
  }
}

/** After a reconnect: server truth wins for anything it knows about. */
export function mergeAnswers(state: AnswersState, answers: AnswerRead[]): AnswersState {
  return answers.reduce((s, a) => ({ ...s, items: upsert(s.items, a) }), state);
}

/**
 * The answer to read out: the newest one to something the interviewer said. A lookup typed while
 * it streams runs alongside it and must not push it off the screen.
 */
export function latestSpoken(state: AnswersState): AnswerRead | undefined {
  return state.items.findLast((a) => a.origin !== "typed");
}

/** The newest typed lookup, if it came after the newest spoken answer. */
export function latestLookup(state: AnswersState): AnswerRead | undefined {
  const last = state.items.at(-1);
  return last?.origin === "typed" ? last : undefined;
}

/** What Stop/Esc should stop: the spoken answer being written, else a lookup being written. */
export function stoppable(state: AnswersState): AnswerRead | undefined {
  return (
    state.items.findLast((a) => a.status === "streaming" && a.origin !== "typed") ??
    state.items.findLast((a) => a.status === "streaming")
  );
}

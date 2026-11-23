/** Live suggested-answer state, updated from socket events. */
import type { AnswerRead } from "./api";

export interface AnswersState {
  items: AnswerRead[]; // oldest first
  /** Answer to flash because the interviewer repeated its question. */
  highlightedId: string | null;
  /** Bumped on every duplicate, so the same answer can flash again. */
  highlightSeq: number;
}

export const EMPTY_ANSWERS: AnswersState = { items: [], highlightedId: null, highlightSeq: 0 };

export type AnswerEvent =
  | { type: "answer_started"; answer: AnswerRead }
  | { type: "answer_delta"; answer_id: string; text: string }
  | { type: "answer_completed" | "answer_cancelled" | "answer_failed"; answer: AnswerRead }
  | { type: "question_duplicate"; answer_id: string; question: string };

function upsert(items: AnswerRead[], answer: AnswerRead): AnswerRead[] {
  const index = items.findIndex((a) => a.id === answer.id);
  if (index === -1) return [...items, answer].sort((a, b) => a.created_at.localeCompare(b.created_at));
  const copy = [...items];
  copy[index] = answer;
  return copy;
}

export function applyAnswerEvent(state: AnswersState, event: AnswerEvent): AnswersState {
  switch (event.type) {
    case "answer_started":
    case "answer_completed":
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
      return { ...state, highlightedId: event.answer_id, highlightSeq: state.highlightSeq + 1 };
  }
}

/** After a reconnect: server truth wins for anything it knows about. */
export function mergeAnswers(state: AnswersState, answers: AnswerRead[]): AnswersState {
  return answers.reduce((s, a) => ({ ...s, items: upsert(s.items, a) }), state);
}

export const isStreaming = (answer: AnswerRead) => answer.status === "streaming";

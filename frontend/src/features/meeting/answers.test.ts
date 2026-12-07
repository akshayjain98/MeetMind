import { describe, expect, it } from "vitest";

import { EMPTY_ANSWERS, type AnswerEvent, applyAnswerEvent, latestLookup, latestSpoken, mergeAnswers, stoppable } from "./answers";
import { answer } from "./test-fakes";


const apply = (...events: AnswerEvent[]) => events.reduce(applyAnswerEvent, EMPTY_ANSWERS);

describe("answers state", () => {
  it("streams deltas into an answer and replaces it on completion", () => {
    const streaming = apply(
      { type: "answer_started", answer: answer() },
      { type: "answer_delta", answer_id: "a1", text: "I built " },
      { type: "answer_delta", answer_id: "a1", text: "it with Kafka." },
    );
    expect(streaming.items[0]?.answer_text).toBe("I built it with Kafka.");
    const done = applyAnswerEvent(streaming, {
      type: "answer_completed",
      answer: answer({ status: "completed", answer_text: "I built it with Kafka.", missing_information: ["team size"] }),
    });
    expect(done.items).toHaveLength(1);
    expect(done.items[0]).toMatchObject({ status: "completed", missing_information: ["team size"] });
  });

  it("keeps answers in time order and counts duplicate highlights", () => {
    let state = apply(
      { type: "answer_started", answer: answer({ id: "a2", created_at: "2026-01-01T00:01:00Z" }) },
      { type: "answer_started", answer: answer({ id: "a1" }) },
    );
    expect(state.items.map((a) => a.id)).toEqual(["a1", "a2"]);
    state = applyAnswerEvent(state, { type: "question_duplicate", answer_id: "a1", question: "q" });
    state = applyAnswerEvent(state, { type: "question_duplicate", answer_id: "a1", question: "q" });
    expect(state).toMatchObject({ highlightedId: "a1", highlightSeq: 2 });
  });

  it("merges refetched answers, server state winning", () => {
    const state = mergeAnswers(apply({ type: "answer_started", answer: answer() }), [
      answer({ status: "cancelled", answer_text: "Partial" }),
      answer({ id: "a9", created_at: "2026-01-02T00:00:00Z" }),
    ]);
    expect(state.items.map((a) => [a.id, a.status])).toEqual([
      ["a1", "cancelled"],
      ["a9", "streaming"],
    ]);
  });

  it("tracks the turn the copilot is working on until an answer (or a no) arrives", () => {
    const thinking = apply({ type: "copilot_state", state: "thinking", turn: "How did you scale it?" });
    expect(thinking.thinking).toBe("How did you scale it?");
    expect(applyAnswerEvent(thinking, { type: "answer_started", answer: answer() }).thinking).toBeNull();
    expect(applyAnswerEvent(thinking, { type: "copilot_state", state: "idle" }).thinking).toBeNull();
    expect(
      applyAnswerEvent(thinking, { type: "question_duplicate", answer_id: "a1", question: "q" }).thinking,
    ).toBeNull();
  });
});

describe("which answer the live controls act on", () => {
  const spoken = answer({ id: "a1", status: "streaming" });
  const lookup = answer({ id: "a2", origin: "typed", status: "streaming", created_at: "2026-01-01T00:01:00Z" });

  it("prefers the spoken answer over a lookup typed after it", () => {
    const state = { ...EMPTY_ANSWERS, items: [spoken, lookup] };
    expect(latestSpoken(state)?.id).toBe("a1");
    expect(latestLookup(state)?.id).toBe("a2");
    expect(stoppable(state)?.id).toBe("a1");
  });

  it("stops the lookup once the spoken answer is done, and hides an older lookup", () => {
    const done = { ...spoken, status: "completed" as const };
    expect(stoppable({ ...EMPTY_ANSWERS, items: [done, lookup] })?.id).toBe("a2");
    const newer = answer({ id: "a3", created_at: "2026-01-01T00:02:00Z" });
    expect(latestLookup({ ...EMPTY_ANSWERS, items: [done, lookup, newer] })).toBeUndefined();
  });
});

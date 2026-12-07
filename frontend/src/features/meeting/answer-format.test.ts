import { describe, expect, it } from "vitest";

import { FILLERS, fillerFor, splitAnswer, splitLabel } from "./answer-format";

describe("splitAnswer", () => {
  it("splits the opening sentence from the talking points", () => {
    expect(splitAnswer("We chose Postgres for the ledger.\n- strong consistency\n- double-entry in SQL")).toEqual({
      opener: "We chose Postgres for the ledger.",
      sentences: [],
      points: ["strong consistency", "double-entry in SQL"],
    });
  });

  it("handles partial text while streaming", () => {
    expect(splitAnswer("We chose Post")).toEqual({ opener: "We chose Post", sentences: [], points: [] });
    expect(splitAnswer("We chose Postgres.\n- str")).toEqual({
      opener: "We chose Postgres.",
      sentences: [],
      points: ["str"],
    });
    expect(splitAnswer("We chose Postgres.\n-")).toEqual({ opener: "We chose Postgres.", sentences: [], points: [] });
  });

  it("treats a one-paragraph answer as the opener", () => {
    expect(splitAnswer("Sure. Card payments for merchants.")).toEqual({
      opener: "Sure. Card payments for merchants.",
      sentences: [],
      points: [],
    });
  });

  it("keeps a read-aloud script as one sentence per line", () => {
    expect(splitAnswer("We built it on Postgres.\nThe main reason was consistency.\n\nSo each transfer")).toEqual({
      opener: "We built it on Postgres.",
      sentences: ["The main reason was consistency.", "So each transfer"],
      points: [],
    });
  });

  it("accepts other bullet markers and skips blank lines", () => {
    expect(splitAnswer("Yes.\n\n• one\n* two\nthree")).toEqual({
      opener: "Yes.",
      sentences: [],
      points: ["one", "two", "three"],
    });
  });
});

describe("fillerFor", () => {
  it("is stable per answer and one of the fillers", () => {
    expect(fillerFor("a1")).toBe(fillerFor("a1"));
    expect(FILLERS).toContain(fillerFor("4b0e9c1e-0000-4000-8000-000000000000"));
  });
});

describe("splitLabel", () => {
  it("reads outline labels", () => {
    expect(splitLabel("Trade-off: more writes per payment")).toEqual({
      label: "Trade-off",
      text: "more writes per payment",
    });
    expect(splitLabel("Example from my project: the refunds service")).toEqual({
      label: "Example from my project",
      text: "the refunds service",
    });
  });

  it("shows the label as soon as it streams in", () => {
    expect(splitLabel("Situation:")).toEqual({ label: "Situation", text: "" });
  });

  it("leaves ordinary points alone", () => {
    for (const point of [
      "double-entry in SQL",
      "We chose Postgres because the team knew it well: no ramp-up",
      "p99: 120 ms", // lowercase lead-in
      "Latency was 120ms:fast",
    ]) {
      expect(splitLabel(point)).toEqual({ label: null, text: point });
    }
  });
});

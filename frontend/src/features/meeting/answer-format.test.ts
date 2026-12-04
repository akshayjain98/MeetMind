import { describe, expect, it } from "vitest";

import { FILLERS, fillerFor, splitAnswer } from "./answer-format";

describe("splitAnswer", () => {
  it("splits the opening sentence from the talking points", () => {
    expect(splitAnswer("We chose Postgres for the ledger.\n- strong consistency\n- double-entry in SQL")).toEqual({
      opener: "We chose Postgres for the ledger.",
      points: ["strong consistency", "double-entry in SQL"],
    });
  });

  it("handles partial text while streaming", () => {
    expect(splitAnswer("We chose Post")).toEqual({ opener: "We chose Post", points: [] });
    expect(splitAnswer("We chose Postgres.\n- str")).toEqual({ opener: "We chose Postgres.", points: ["str"] });
    expect(splitAnswer("We chose Postgres.\n-")).toEqual({ opener: "We chose Postgres.", points: [] });
  });

  it("treats a one-paragraph answer as the opener", () => {
    expect(splitAnswer("Sure. Card payments for merchants.")).toEqual({
      opener: "Sure. Card payments for merchants.",
      points: [],
    });
  });

  it("accepts other bullet markers and skips blank lines", () => {
    expect(splitAnswer("Yes.\n\n• one\n* two\nthree")).toEqual({ opener: "Yes.", points: ["one", "two", "three"] });
  });
});

describe("fillerFor", () => {
  it("is stable per answer and one of the fillers", () => {
    expect(fillerFor("a1")).toBe(fillerFor("a1"));
    expect(FILLERS).toContain(fillerFor("4b0e9c1e-0000-4000-8000-000000000000"));
  });
});

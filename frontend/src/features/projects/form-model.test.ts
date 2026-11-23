import { describe, expect, it } from "vitest";

import type { ProjectRead } from "./api";
import { EMPTY_PROJECT, missingKeyFields, toFormValues, toPayload } from "./form-model";

const PROJECT: ProjectRead = {
  id: "p1",
  name: "Payments",
  role: "Lead",
  country: null,
  overview: "Card payments.",
  technologies: ["FastAPI"],
  architecture: null,
  features: [{ name: "Refunds", description: null }],
  contribution: "Ledger.",
  challenges: [{ challenge: "Dupes", solution: "Idempotency", outcome: null }],
  implementation_details: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

describe("project form model", () => {
  it("round-trips API data", () => {
    const { id, created_at, updated_at, ...editable } = PROJECT;
    void [id, created_at, updated_at];
    expect(toPayload(toFormValues(PROJECT))).toEqual(editable);
  });

  it("builds a minimal payload from an empty form", () => {
    expect(toPayload({ ...EMPTY_PROJECT, name: "  X " })).toMatchObject({
      name: "X",
      overview: null,
      technologies: [],
      features: [],
    });
  });

  it("reports the key fields that are still empty", () => {
    expect(missingKeyFields(EMPTY_PROJECT)).toEqual([
      "overview",
      "your contribution",
      "technologies",
      "architecture",
    ]);
    expect(missingKeyFields(toFormValues(PROJECT))).toEqual(["architecture"]);
  });
});

import { describe, expect, it } from "vitest";

import type { ProfileRead } from "./api";
import { mapServerPath, toFormValues, toPayload } from "./form-model";

const PROFILE: ProfileRead = {
  id: "00000000-0000-4000-8000-000000000001",
  username: "alice",
  full_name: "Alice Doe",
  headline: null,
  summary: "Builds things.",
  years_of_experience: 8.5,
  experience: [
    { company: "Acme", title: "Lead", start: "2021-03", end: null, highlights: ["Led X", "Built Y"] },
  ],
  technical_skills: [{ name: "Python", level: "expert", years: 8 }, { name: "Go", level: null, years: null }],
  responsibilities: ["Design"],
  communication_style: { tone: "technical", answer_length: "brief", language: "en", notes: null },
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

describe("profile form model", () => {
  it("round-trips API data through the form", () => {
    const payload = toPayload(toFormValues(PROFILE));
    const { id, username, created_at, updated_at, ...editable } = PROFILE;
    void [id, username, created_at, updated_at];
    expect(payload).toEqual(editable);
  });

  it("represents nulls as empty strings in the form", () => {
    const v = toFormValues(PROFILE);
    expect(v.headline).toBe("");
    expect(v.technical_skills[1]).toEqual({ name: "Go", level: "", years: "" });
    expect(v.experience[0]?.highlights).toBe("Led X\nBuilt Y");
  });

  it("trims, nulls blanks and splits highlights when building the payload", () => {
    const v = toFormValues(PROFILE);
    v.headline = "   ";
    v.years_of_experience = "";
    v.experience[0]!.highlights = "  one \n\n two  \n";
    v.communication_style.language = " ";
    const p = toPayload(v);
    expect(p.headline).toBeNull();
    expect(p.years_of_experience).toBeNull();
    expect(p.experience?.[0]?.highlights).toEqual(["one", "two"]);
    expect(p.communication_style?.language).toBe("en");
  });

  it.each([
    ["full_name", "full_name"],
    ["experience.0.title", "experience.0.title"],
    ["experience.1.highlights.3", "experience.1.highlights"],
    ["responsibilities.2", "responsibilities.2.value"],
    ["technical_skills", null],
  ])("maps server path %s to form field %s", (api, field) => {
    expect(mapServerPath(api)).toBe(field);
  });
});

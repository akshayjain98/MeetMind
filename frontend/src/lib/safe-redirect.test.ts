import { describe, expect, it } from "vitest";

import { safeNextPath } from "./safe-redirect";

describe("safeNextPath", () => {
  it.each([
    ["/profile", "/profile"],
    ["/project?tab=docs#top", "/project?tab=docs#top"],
  ])("keeps same-origin path %s", (input, expected) => {
    expect(safeNextPath(input)).toBe(expected);
  });

  it.each([
    null,
    undefined,
    "",
    "profile",
    "//evil.example/x",
    "/\\evil.example",
    "https://evil.example",
    "javascript:alert(1)",
    "/login",
    "/login?next=/x",
  ])("falls back for unsafe or looping target %s", (input) => {
    expect(safeNextPath(input)).toBe("/");
  });

  it("uses the provided fallback", () => {
    expect(safeNextPath("//x", "/home")).toBe("/home");
  });
});

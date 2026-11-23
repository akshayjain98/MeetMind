import { describe, expect, it } from "vitest";

import { ApiError, toApiError } from "./errors";

describe("toApiError", () => {
  it("parses the backend error envelope", () => {
    const err = toApiError(
      409,
      { error: { code: "conflict", message: "exists", details: null, request_id: "rid-1" } },
      "header-rid",
    );
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 409, code: "conflict", message: "exists", requestId: "rid-1" });
  });

  it("falls back to the header request id and a generic message for unknown bodies", () => {
    const err = toApiError(502, "<html>Bad gateway</html>", "header-rid");
    expect(err).toMatchObject({ status: 502, code: "unexpected_response", requestId: "header-rid" });
    expect(err.message).toContain("502");
  });
});

describe("ApiError.fieldErrors", () => {
  it("maps body validation errors to dotted paths, keeping the first per path", () => {
    const err = new ApiError({
      status: 422,
      code: "validation_error",
      message: "Request validation failed.",
      details: [
        { loc: ["body", "username"], msg: "too short", type: "x" },
        { loc: ["body", "username"], msg: "second", type: "x" },
        { loc: ["query", "page"], msg: "ignored", type: "x" },
        { loc: ["body", "experience", 0, "title"], msg: "required", type: "x" },
        { loc: ["body", "technical_skills"], msg: "Value error, duplicate skill: Go", type: "x" },
        { loc: ["body"], msg: "whole body", type: "x" },
        "garbage",
      ],
    });
    expect(err.fieldErrors).toEqual({
      username: "too short",
      "experience.0.title": "required",
      technical_skills: "duplicate skill: Go",
      "": "whole body",
    });
  });

  it("is empty for non-validation errors", () => {
    expect(new ApiError({ status: 401, code: "unauthenticated", message: "x" }).fieldErrors).toEqual({});
  });
});

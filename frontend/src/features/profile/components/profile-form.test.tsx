import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/errors";

import type { ProfileRead } from "../api";
import { ProfileForm } from "./profile-form";

const PROFILE: ProfileRead = {
  id: "00000000-0000-4000-8000-000000000001",
  username: "alice",
  full_name: "Alice Doe",
  headline: null,
  summary: null,
  years_of_experience: null,
  experience: [],
  technical_skills: [],
  responsibilities: [],
  communication_style: { tone: "conversational", answer_length: "brief", language: "en", notes: null },
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

function setup(onSave = vi.fn(async (p: unknown) => ({ ...PROFILE, ...(p as object) }) as ProfileRead)) {
  render(<ProfileForm initial={PROFILE} onSave={onSave} />);
  return { onSave, user: userEvent.setup() };
}

describe("ProfileForm", () => {
  it("starts clean, becomes dirty on edit, and saves the mapped payload", async () => {
    const { onSave, user } = setup();
    expect(screen.getByText("All changes saved")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Headline"), "Senior Engineer");
    await user.click(screen.getByRole("button", { name: /Add responsibility/ }));
    await user.type(screen.getByLabelText("Responsibility 1"), "System design");
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(onSave).toHaveBeenCalledWith(
      expect.objectContaining({
        full_name: "Alice Doe",
        headline: "Senior Engineer",
        responsibilities: ["System design"],
        summary: null,
      }),
    );
    expect(await screen.findByText("All changes saved")).toBeInTheDocument();
  });

  it("blocks saving incomplete repeatable rows", async () => {
    const { onSave, user } = setup();
    await user.click(screen.getByRole("button", { name: /Add role/ }));
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    const role = screen.getByRole("group", { name: "Role 1" });
    expect(within(role).getByText("Enter the company.")).toBeInTheDocument();
    expect(onSave).not.toHaveBeenCalled();
  });

  it("validates date order client-side", async () => {
    const { user } = setup();
    await user.click(screen.getByRole("button", { name: /Add role/ }));
    await user.type(screen.getByLabelText(/^Company/), "Acme");
    await user.type(screen.getByLabelText(/^Title/), "Dev");
    // jsdom doesn't emulate typing into <input type="month">; set values directly.
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2024-05" } });
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "2023-01" } });
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Can't be before the start.")).toBeInTheDocument();
  });

  it("attaches server validation errors to nested fields and lists the rest", async () => {
    const onSave = vi.fn(async () => {
      throw new ApiError({
        status: 422,
        code: "validation_error",
        message: "Request validation failed.",
        details: [
          { loc: ["body", "responsibilities", 0], msg: "String should have at most 2000 characters", type: "x" },
          { loc: ["body", "technical_skills"], msg: "Value error, duplicate skill: Go", type: "x" },
        ],
      });
    });
    const { user } = setup(onSave);
    await user.click(screen.getByRole("button", { name: /Add responsibility/ }));
    await user.type(screen.getByLabelText("Responsibility 1"), "x");
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByText("String should have at most 2000 characters")).toBeInTheDocument();
    expect(screen.getByText("technical_skills: duplicate skill: Go")).toBeInTheDocument();
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument(); // edits kept
  });

  it("discard restores the last saved values", async () => {
    const { user } = setup();
    await user.type(screen.getByLabelText("Headline"), "Temp");
    await user.click(screen.getByRole("button", { name: "Discard" }));
    expect(screen.getByLabelText("Headline")).toHaveValue("");
  });
});

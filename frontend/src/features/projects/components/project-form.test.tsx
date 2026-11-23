import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ProjectRead } from "../api";
import { EMPTY_PROJECT } from "../form-model";
import { ProjectForm } from "./project-form";

const saved = (p: object): ProjectRead =>
  ({ ...EMPTY_PROJECT, id: "p1", created_at: "", updated_at: "", ...p }) as unknown as ProjectRead;

describe("ProjectForm", () => {
  it("requires a name", async () => {
    const onSave = vi.fn();
    const user = userEvent.setup();
    render(<ProjectForm mode="create" initial={EMPTY_PROJECT} onSave={onSave} />);
    await user.click(screen.getByRole("button", { name: "Create project" }));
    expect(screen.getByText("Enter a project name.")).toBeInTheDocument();
    expect(onSave).not.toHaveBeenCalled();
  });

  it("create mode resets to blank after saving (route stays mounted under Activity)", async () => {
    const onSave = vi.fn(async (p: object) => saved(p));
    const user = userEvent.setup();
    render(<ProjectForm mode="create" initial={EMPTY_PROJECT} onSave={onSave} />);
    await user.type(screen.getByLabelText(/Project name/), "Payments");
    await user.type(screen.getByLabelText("Technologies"), "Kafka{Enter}");
    await user.click(screen.getByRole("button", { name: "Create project" }));

    expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ name: "Payments", technologies: ["Kafka"] }));
    expect(await screen.findByText("All changes saved")).toBeInTheDocument();
    expect(screen.getByLabelText(/Project name/)).toHaveValue("");
  });

  it("edit mode keeps the saved values as the new baseline", async () => {
    const onSave = vi.fn(async (p: object) => saved(p));
    const user = userEvent.setup();
    render(<ProjectForm mode="edit" initial={{ ...EMPTY_PROJECT, name: "Old" }} onSave={onSave} />);
    const name = screen.getByLabelText(/Project name/);
    await user.clear(name);
    await user.type(name, "New");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("All changes saved")).toBeInTheDocument();
    expect(name).toHaveValue("New");
  });

  it("shows which key fields are missing and updates as you type", async () => {
    const user = userEvent.setup();
    render(<ProjectForm mode="create" initial={EMPTY_PROJECT} onSave={vi.fn()} />);
    expect(screen.getByText(/overview, your contribution, technologies, architecture/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Overview"), "Card payments");
    expect(screen.getByText(/relies most on: your contribution, technologies, architecture/)).toBeInTheDocument();
  });

  it("shows a duplicate-name conflict as a form error", async () => {
    const { ApiError } = await import("@/lib/api/errors");
    const onSave = vi.fn(async () => {
      throw new ApiError({ status: 409, code: "conflict", message: "You already have a project named 'X'." });
    });
    const user = userEvent.setup();
    render(<ProjectForm mode="create" initial={EMPTY_PROJECT} onSave={onSave} />);
    await user.type(screen.getByLabelText(/Project name/), "X");
    await user.click(screen.getByRole("button", { name: "Create project" }));
    expect(await screen.findByText("You already have a project named 'X'.")).toBeInTheDocument();
  });
});

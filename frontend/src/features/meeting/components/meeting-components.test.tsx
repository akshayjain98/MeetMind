import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ProjectsApi } from "@/features/projects/api";

import { formatElapsed } from "./elapsed";
import { MeetingSetup } from "./meeting-setup";
import { SourceCard } from "./source-card";

const projectsApi = (list: { id: string; name: string }[]): ProjectsApi => ({
  list: vi.fn(async () => list.map((p) => ({ ...p, role: null, technologies: [], updated_at: "" }))),
  get: vi.fn(),
  create: vi.fn(),
  update: vi.fn(),
  remove: vi.fn(),
});

describe("MeetingSetup", () => {
  it("points to project creation when there are no projects", async () => {
    render(<MeetingSetup starting={false} onStart={vi.fn()} projectsApi={projectsApi([])} />);
    expect(await screen.findByRole("link", { name: "Create your project" })).toHaveAttribute("href", "/project/new");
  });

  it("starts with the first project and chosen sources", async () => {
    const onStart = vi.fn();
    const user = userEvent.setup();
    render(
      <MeetingSetup starting={false} onStart={onStart} projectsApi={projectsApi([{ id: "p1", name: "Payments" }])} />,
    );
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Project" })).toHaveTextContent("Payments"));
    await user.type(screen.getByRole("textbox", { name: "Title" }), " Round 1 ");
    await user.click(screen.getByRole("switch", { name: "Microphone (you)" }));
    await user.click(screen.getByRole("button", { name: "Start meeting" }));
    expect(onStart).toHaveBeenCalledWith({
      projectId: "p1",
      projectName: "Payments",
      title: "Round 1",
      sources: { microphone: false, tab: true },
    });
  });

  it("can't start with no sources", async () => {
    const user = userEvent.setup();
    render(<MeetingSetup starting={false} onStart={vi.fn()} projectsApi={projectsApi([{ id: "p1", name: "P" }])} />);
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Project" })).toHaveTextContent("P"));
    await user.click(screen.getByRole("switch", { name: "Microphone (you)" }));
    await user.click(screen.getByRole("switch", { name: /Meeting tab audio/ }));
    expect(screen.getByRole("button", { name: "Start meeting" })).toBeDisabled();
  });
});

describe("SourceCard", () => {
  const base = { enabled: true, levelDbfs: -30, server: null, error: null } as const;

  it("shows level and server confirmation", () => {
    render(
      <SourceCard
        source="tab"
        view={{ ...base, status: "active", server: { state: "active", frames: 50, seconds: 5, gaps: 2, out_of_order: 0, level_dbfs: -30, receiving: true } }}
        onRestart={vi.fn()}
      />,
    );
    expect(screen.getByRole("meter", { name: "Meeting audio level" })).toHaveAttribute("aria-valuenow", "-30");
    expect(screen.getByText("Server receiving · 5 s · 2 gaps")).toBeInTheDocument();
  });

  it("offers to reshare a stopped tab", async () => {
    const onRestart = vi.fn();
    render(<SourceCard source="tab" view={{ ...base, status: "ended" }} onRestart={onRestart} />);
    await userEvent.setup().click(screen.getByRole("button", { name: "Reshare tab audio" }));
    expect(onRestart).toHaveBeenCalled();
  });
});

it("formatElapsed", () => {
  expect([formatElapsed(0), formatElapsed(65_000), formatElapsed(3_725_000)]).toEqual(["00:00", "01:05", "1:02:05"]);
});

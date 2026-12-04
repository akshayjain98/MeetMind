import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PrepApi, PrepState, PreparedAnswer } from "../api";
import { POLL_INTERVAL_MS, PrepPanel } from "./prep-panel";

vi.mock("sonner", () => ({ toast: { error: vi.fn(), success: vi.fn() } }));
const { toast } = await import("sonner");

afterEach(() => vi.useRealTimers());

const item = (o: Partial<PreparedAnswer> = {}): PreparedAnswer => ({
  id: "p1",
  question: "Why Postgres?",
  answer_text: "We needed strict consistency.\n- double-entry in SQL",
  missing_information: [],
  evidence: [],
  status: "ready",
  origin: "suggested",
  edited: false,
  error_message: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  ...o,
});

const state = (o: Partial<PrepState> = {}): PrepState => ({ suggesting: false, suggest_error: null, items: [], ...o });

function fakeApi(o: Partial<PrepApi> = {}): PrepApi {
  return {
    get: vi.fn().mockResolvedValue(state()),
    suggest: vi.fn().mockResolvedValue(state({ suggesting: true })),
    add: vi.fn().mockImplementation((_p: string, question: string) =>
      Promise.resolve(item({ id: "new", question, answer_text: "", status: "pending", origin: "manual" })),
    ),
    update: vi.fn().mockImplementation((_p: string, id: string, question: string, answer_text: string) =>
      Promise.resolve(item({ id, question, answer_text, edited: true })),
    ),
    regenerate: vi.fn().mockImplementation((_p: string, id: string) =>
      Promise.resolve(item({ id, answer_text: "", status: "pending" })),
    ),
    remove: vi.fn().mockResolvedValue(undefined),
    ...o,
  };
}

describe("PrepPanel", () => {
  it("shows the empty state", async () => {
    render(<PrepPanel projectId="pr1" api={fakeApi()} />);
    expect(await screen.findByText(/No prepared answers yet/)).toBeInTheDocument();
  });

  it("suggests questions and polls until every answer is written", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const get = vi
      .fn()
      .mockResolvedValueOnce(state())
      .mockResolvedValueOnce(state({ items: [item({ answer_text: "", status: "pending" })] }))
      .mockResolvedValue(state({ items: [item()] }));
    const api = fakeApi({ get });
    render(<PrepPanel projectId="pr1" api={api} />);
    await screen.findByText(/No prepared answers yet/);

    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(
      screen.getByRole("button", { name: "Suggest questions" }),
    );
    expect(api.suggest).toHaveBeenCalledWith("pr1", 15);
    expect(await screen.findByRole("button", { name: "Suggesting…" })).toBeDisabled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS);
    });
    expect(await screen.findByText("Writing…")).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS);
    });
    expect(await screen.findByText("We needed strict consistency.")).toBeInTheDocument();
    expect(screen.getByText("double-entry in SQL")).toBeInTheDocument();
    expect(screen.getByText("1 of 1 ready")).toBeInTheDocument();

    const calls = get.mock.calls.length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3);
    });
    expect(get.mock.calls.length).toBe(calls);
  });

  it("adds your own question", async () => {
    const api = fakeApi();
    const user = userEvent.setup();
    render(<PrepPanel projectId="pr1" api={api} />);
    await screen.findByText(/No prepared answers yet/);
    await user.type(screen.getByRole("textbox", { name: "Your own question" }), "Why Kafka?");
    await user.click(screen.getByRole("button", { name: "Add" }));
    expect(api.add).toHaveBeenCalledWith("pr1", "Why Kafka?");
    expect(await screen.findByText("Why Kafka?")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Your own question" })).toHaveValue("");
  });

  it("edits, rewrites and deletes an answer", async () => {
    const api = fakeApi({ get: vi.fn().mockResolvedValue(state({ items: [item()] })) });
    const user = userEvent.setup();
    render(<PrepPanel projectId="pr1" api={api} />);
    await screen.findByText("Why Postgres?");

    await user.click(screen.getByRole("button", { name: "Edit: Why Postgres?" }));
    const answer = screen.getByRole("textbox", { name: "Answer" });
    await user.clear(answer);
    await user.type(answer, "Because of ACID.");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(api.update).toHaveBeenCalledWith("pr1", "p1", "Why Postgres?", "Because of ACID.");
    expect(await screen.findByText("Because of ACID.")).toBeInTheDocument();
    expect(screen.getByText("Your answer")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Rewrite answer: Why Postgres?" }));
    expect(api.regenerate).toHaveBeenCalledWith("pr1", "p1");
    expect(await screen.findByText("Writing…")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Delete: Why Postgres?" }));
    expect(api.remove).toHaveBeenCalledWith("pr1", "p1");
    expect(within(document.body).queryByText("Why Postgres?")).not.toBeInTheDocument();
  });

  it("surfaces errors", async () => {
    const api = fakeApi({
      get: vi.fn().mockResolvedValue(state({ suggest_error: "Model request timed out." })),
      add: vi.fn().mockRejectedValue(new Error("That question is already in the list.")),
    });
    const user = userEvent.setup();
    render(<PrepPanel projectId="pr1" api={api} />);
    expect(await screen.findByText("Model request timed out.")).toBeInTheDocument();
    await user.type(screen.getByRole("textbox", { name: "Your own question" }), "Why Postgres?");
    await user.click(screen.getByRole("button", { name: "Add" }));
    expect(toast.error).toHaveBeenCalledWith("That question is already in the list.");
  });
});

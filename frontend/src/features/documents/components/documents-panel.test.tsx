import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { doc, fakeDocumentsApi } from "../test-helpers";
import { DocumentsPanel, POLL_INTERVAL_MS } from "./documents-panel";

vi.mock("sonner", () => ({ toast: { error: vi.fn(), success: vi.fn() } }));
const { toast } = await import("sonner");

afterEach(() => vi.useRealTimers());

describe("DocumentsPanel", () => {
  it("shows the empty state", async () => {
    render(<DocumentsPanel projectId="p1" api={fakeDocumentsApi()} />);
    expect(await screen.findByText("No documents yet.")).toBeInTheDocument();
  });

  it("polls while processing and stops once ready", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const list = vi
      .fn()
      .mockResolvedValueOnce([doc({ status: "processing" })])
      .mockResolvedValue([doc({ status: "ready", chunk_count: 7 })]);
    render(<DocumentsPanel projectId="p1" api={fakeDocumentsApi({ list })} />);

    expect(await screen.findByText("Processing")).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS);
    });
    expect(await screen.findByText("Ready")).toBeInTheDocument();
    expect(screen.getByText(/7 chunks/)).toBeInTheDocument();

    const calls = list.mock.calls.length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3);
    });
    expect(list.mock.calls.length).toBe(calls); // no more polling
  });

  it("uploads chosen files and rejects bad ones before sending", async () => {
    const api = fakeDocumentsApi();
    const user = userEvent.setup({ applyAccept: false });
    render(<DocumentsPanel projectId="p1" api={api} />);
    await screen.findByText("No documents yet.");

    await user.upload(screen.getByLabelText("Upload documents"), [
      new File(["# hi"], "notes.md"),
      new File(["MZ"], "virus.exe"),
    ]);

    expect(api.upload).toHaveBeenCalledTimes(1);
    expect(api.upload).toHaveBeenCalledWith("p1", expect.objectContaining({ name: "notes.md" }));
    expect(toast.error).toHaveBeenCalledWith(expect.stringContaining("virus.exe: unsupported"));
    expect(await screen.findByText("notes.md")).toBeInTheDocument();
    expect(screen.getByText("Queued")).toBeInTheDocument();
  });

  it("surfaces server rejections", async () => {
    const { ApiError } = await import("@/lib/api/errors");
    const api = fakeDocumentsApi({
      upload: vi.fn(async () => {
        throw new ApiError({ status: 409, code: "conflict", message: "Already uploaded." });
      }),
    });
    const user = userEvent.setup();
    render(<DocumentsPanel projectId="p1" api={api} />);
    await screen.findByText("No documents yet.");
    await user.upload(screen.getByLabelText("Upload documents"), new File(["x"], "a.txt"));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("a.txt: Already uploaded."));
  });

  it("shows failures with a retry", async () => {
    const api = fakeDocumentsApi({
      list: vi.fn(async () => [doc({ status: "failed", error_message: "PDF is password-protected." })]),
    });
    const user = userEvent.setup();
    render(<DocumentsPanel projectId="p1" api={api} />);
    expect(await screen.findByText("PDF is password-protected.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(api.reprocess).toHaveBeenCalledWith("p1", "d1");
  });

  it("deletes after confirmation", async () => {
    const api = fakeDocumentsApi({ list: vi.fn(async () => [doc()]) });
    const user = userEvent.setup();
    render(<DocumentsPanel projectId="p1" api={api} />);
    await user.click(await screen.findByRole("button", { name: "Delete design.md" }));
    await user.click(screen.getByRole("button", { name: "Delete" }));
    expect(api.remove).toHaveBeenCalledWith("p1", "d1");
    await waitFor(() => expect(screen.queryByText("design.md")).not.toBeInTheDocument());
  });
});

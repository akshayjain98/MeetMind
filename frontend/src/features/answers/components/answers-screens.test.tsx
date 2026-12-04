import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { MeetingSummary } from "@/features/meeting/api";
import { MEETING, answer, makeRig } from "@/features/meeting/test-fakes";

import { MeetingHistoryScreen } from "./meeting-history-screen";
import { MeetingReviewScreen } from "./meeting-review-screen";

const summary: MeetingSummary = {
  id: "m1",
  title: "Acme round 1",
  status: "ended",
  project_id: "p1",
  project_name: "Ledger",
  started_at: "2026-01-01T10:00:00Z",
  ended_at: "2026-01-01T10:30:00Z",
  created_at: "2026-01-01T10:00:00Z",
  answer_count: 3,
  segment_count: 40,
};

describe("MeetingHistoryScreen", () => {
  it("lists meetings with counts", async () => {
    const { api } = makeRig();
    vi.mocked(api.listAll).mockResolvedValue([summary]);
    render(<MeetingHistoryScreen api={api} />);
    const list = await screen.findByRole("list", { name: "Meetings" });
    expect(within(list).getByRole("link")).toHaveAttribute("href", "/answers/m1");
    expect(list).toHaveTextContent("Acme round 1");
    expect(list).toHaveTextContent("3 answers");
    expect(list).toHaveTextContent("40 lines");
  });

  it("has an empty state", async () => {
    const { api } = makeRig();
    render(<MeetingHistoryScreen api={api} />);
    expect(await screen.findByText("No meetings yet")).toBeInTheDocument();
  });
});

describe("MeetingReviewScreen", () => {
  it("shows questions, answers and the transcript", async () => {
    const { api } = makeRig();
    vi.mocked(api.get).mockResolvedValue({ ...MEETING, title: "Acme round 1" });
    vi.mocked(api.answers).mockResolvedValue([answer({ status: "completed", answer_text: "With Kafka." })]);
    vi.mocked(api.transcript).mockResolvedValue([
      { id: "s0", sequence: 0, source: "tab", speaker_role: "interviewer", start_ms: 0, end_ms: 900, text: "How did you build the ledger?", language: "en" },
    ]);
    render(<MeetingReviewScreen meetingId="m1" api={api} />);
    expect(await screen.findByRole("heading", { name: "Acme round 1" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Questions and answers" })).toHaveTextContent("With Kafka.");
    expect(screen.getByRole("log", { name: "Live transcript" })).toHaveTextContent("How did you build the ledger?");
  });

  it("shows how quickly answers started", async () => {
    const { api } = makeRig();
    vi.mocked(api.get).mockResolvedValue({ ...MEETING, title: "Acme round 1" });
    vi.mocked(api.answers).mockResolvedValue([
      answer({ id: "a1", status: "completed", answer_text: "One.", speech_to_first_token_ms: 2_400, first_token_ms: 600 }),
      answer({ id: "a2", status: "completed", answer_text: "Two.", speech_to_first_token_ms: 1_800 }),
      answer({ id: "a3", status: "completed", answer_text: "Three.", speech_to_first_token_ms: 3_100 }),
      answer({ id: "a4", status: "completed", answer_text: "Untimed." }), // no timing: excluded
    ]);
    render(<MeetingReviewScreen meetingId="m1" api={api} />);
    expect(await screen.findByText(/typically started 2\.4 s after a question/)).toBeInTheDocument();
    expect(screen.getByText("Started 1.8 s after the question ended")).toBeInTheDocument();
    expect(screen.getAllByText(/^Started .* after the question ended$/)).toHaveLength(3);
  });
});

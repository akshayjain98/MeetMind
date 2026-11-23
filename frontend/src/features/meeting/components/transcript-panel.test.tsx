import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { EMPTY_TRANSCRIPT, type TranscriptState } from "../transcript";
import { TranscriptPanel } from "./transcript-panel";

it("renders speakers, times, partials and the speaking indicator", () => {
  const transcript: TranscriptState = {
    finals: [
      { id: "s0", sequence: 0, source: "tab", speaker_role: "interviewer", start_ms: 65_000, end_ms: 67_000, text: "Why Kafka?", language: "en" },
    ],
    partials: {
      "microphone-1": { utteranceId: "microphone-1", source: "microphone", speakerRole: "user", startMs: 68_000, text: "Because we needed" },
    },
    speaking: { tab: false, microphone: true },
  };
  render(<TranscriptPanel transcript={transcript} />);
  const log = screen.getByRole("log", { name: "Live transcript" });
  expect(log).toHaveTextContent("Interviewer01:05Why Kafka?");
  expect(log).toHaveTextContent("You01:08Because we needed…");
  expect(screen.getByText("You speaking…")).toBeInTheDocument();
});

it("shows a waiting message before anyone speaks", () => {
  render(<TranscriptPanel transcript={EMPTY_TRANSCRIPT} />);
  expect(screen.getByText("Waiting for someone to speak…")).toBeInTheDocument();
});

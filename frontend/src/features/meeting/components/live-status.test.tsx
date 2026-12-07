import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { EMPTY_ANSWERS } from "../answers";
import { answer } from "../test-fakes";
import { EMPTY_TRANSCRIPT, type TranscriptState } from "../transcript";
import { LiveStatus, liveStatus, liveWords } from "./live-status";

const talking: TranscriptState = {
  ...EMPTY_TRANSCRIPT,
  speaking: { microphone: false, tab: true },
  partials: {
    "tab-3": { utteranceId: "tab-3", source: "tab", speakerRole: "interviewer", startMs: 9000, text: "So how did you" },
  },
};

describe("liveStatus", () => {
  it("walks through listening, hearing, thinking, speaking and ready", () => {
    expect(liveStatus(EMPTY_ANSWERS, EMPTY_TRANSCRIPT, false).step).toBe("listening");
    expect(liveStatus(EMPTY_ANSWERS, talking, false).step).toBe("hearing");
    const thinking = { ...EMPTY_ANSWERS, thinking: "So how did you scale it?" };
    expect(liveStatus(thinking, EMPTY_TRANSCRIPT, false).step).toBe("thinking");
    const writing = { ...EMPTY_ANSWERS, items: [answer({ answer_text: "We sharded it." })] };
    expect(liveStatus(writing, talking, false).step).toBe("speak");
    const done = { ...EMPTY_ANSWERS, items: [answer({ status: "completed", answer_text: "We sharded it." })] };
    expect(liveStatus(done, EMPTY_TRANSCRIPT, false).step).toBe("ready");
    expect(liveStatus(done, EMPTY_TRANSCRIPT, true).step).toBe("reconnecting");
  });

  it("ignores typed lookups, which aren't spoken", () => {
    const lookup = { ...EMPTY_ANSWERS, items: [answer({ origin: "typed", answer_text: "40 ms" })] };
    expect(liveStatus(lookup, EMPTY_TRANSCRIPT, false).step).toBe("listening");
  });

  it("keeps following the spoken answer when a lookup is typed during it", () => {
    const both = {
      ...EMPTY_ANSWERS,
      items: [
        answer({ id: "a1", answer_text: "We sharded it." }),
        answer({ id: "a2", origin: "typed", created_at: "2026-01-01T00:01:00Z", answer_text: "40 ms" }),
      ],
    };
    expect(liveStatus(both, EMPTY_TRANSCRIPT, false).step).toBe("speak");
  });
});

describe("LiveStatus", () => {
  it("shows the interviewer's words while they speak, unless turned off", () => {
    expect(liveWords(EMPTY_ANSWERS, talking)).toBe("So how did you");
    const { rerender } = render(<LiveStatus answers={EMPTY_ANSWERS} transcript={talking} reconnecting={false} />);
    expect(screen.getByRole("status")).toHaveTextContent("Interviewer is talking…");
    expect(screen.getByLabelText("Interviewer's words")).toHaveTextContent("So how did you");
    rerender(<LiveStatus answers={EMPTY_ANSWERS} transcript={talking} reconnecting={false} showLiveWords={false} />);
    expect(screen.queryByLabelText("Interviewer's words")).not.toBeInTheDocument();
  });
});

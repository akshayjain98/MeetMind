import { describe, expect, it } from "vitest";

import type { TranscriptSegment } from "./api";
import { EMPTY_TRANSCRIPT, type TranscriptEvent, applyTranscriptEvent, mergeFinals, transcriptLines } from "./transcript";

const seg = (id: string, start: number, text: string, role: TranscriptSegment["speaker_role"] = "interviewer"): TranscriptSegment => ({
  id,
  sequence: Number(id.replace(/\D/g, "")),
  source: role === "user" ? "microphone" : "tab",
  speaker_role: role,
  start_ms: start,
  end_ms: start + 1000,
  text,
  language: "en",
});

const apply = (...events: TranscriptEvent[]) => events.reduce(applyTranscriptEvent, EMPTY_TRANSCRIPT);

describe("transcript state", () => {
  it("shows a partial, then replaces it with the final", () => {
    const partial = apply(
      { type: "speech", source: "tab", speaking: true, utterance_id: "tab-1" },
      { type: "transcript_partial", utterance_id: "tab-1", source: "tab", speaker_role: "interviewer", start_ms: 0, text: "How did" },
    );
    expect(partial.speaking.tab).toBe(true);
    expect(transcriptLines(partial)).toEqual([
      { kind: "partial", key: "partial-tab-1", speakerRole: "interviewer", startMs: 0, text: "How did" },
    ]);

    const final = [
      { type: "speech", source: "tab", speaking: false, utterance_id: "tab-1" } as const,
      { type: "transcript_final", utterance_id: "tab-1", segment: seg("s0", 0, "How did you scale it?") } as const,
    ].reduce(applyTranscriptEvent, partial);
    expect(final.partials).toEqual({});
    expect(final.speaking.tab).toBe(false);
    expect(transcriptLines(final).map((l) => [l.kind, l.text])).toEqual([["final", "How did you scale it?"]]);
  });

  it("drops a partial when its utterance is discarded", () => {
    const state = apply(
      { type: "transcript_partial", utterance_id: "tab-1", source: "tab", speaker_role: "interviewer", start_ms: 0, text: "uh" },
      { type: "transcript_discard", utterance_id: "tab-1" },
    );
    expect(transcriptLines(state)).toEqual([]);
  });

  it("orders both speakers by time and de-duplicates refetched segments", () => {
    let state = apply(
      { type: "transcript_final", utterance_id: "a", segment: seg("s1", 5_000, "Answer", "user") },
      { type: "transcript_final", utterance_id: "b", segment: seg("s0", 1_000, "Question") },
    );
    state = mergeFinals(state, [seg("s0", 1_000, "Question"), seg("s2", 9_000, "Follow-up")]);
    expect(transcriptLines(state).map((l) => l.text)).toEqual(["Question", "Answer", "Follow-up"]);
  });
});

import { afterEach, describe, expect, it, vi } from "vitest";

import { LiveMeetingController, type LiveMeetingSnapshot, type StartOptions } from "./controller";
import { makeRig } from "./test-fakes";

const BOTH: StartOptions = {
  projectId: "p1",
  projectName: "Payments",
  title: "Round 1",
  sources: { microphone: true, tab: true },
};

function setup(rigOverrides: Parameters<typeof makeRig>[0] = {}) {
  const rig = makeRig(rigOverrides);
  const snapshots: LiveMeetingSnapshot[] = [];
  const controller = new LiveMeetingController(rig.deps, (s) => snapshots.push(s));
  const latest = () => controller.getSnapshot();
  return { ...rig, controller, snapshots, latest };
}

/** Drive start() through the socket handshake. */
async function startLive(t: ReturnType<typeof setup>, options = BOTH) {
  const started = t.controller.start(options);
  await vi.waitFor(() => expect(t.sockets).toHaveLength(1));
  t.sockets[0]!.open();
  t.sockets[0]!.serverSend({ type: "ready", meeting_id: "m1", sources: [] });
  await started;
  return t.sockets[0]!;
}

afterEach(() => vi.useRealTimers());

describe("LiveMeetingController start", () => {
  it("acquires tab then mic, then creates the meeting, connects and streams", async () => {
    const t = setup();
    const socket = await startLive(t);

    expect(t.calls).toEqual(["tab", "mic", "create"]);
    expect(socket.url).toBe("ws://test/api/v1/ws/meetings/m1?ticket=ticket-1");
    expect(socket.binaryType).toBe("arraybuffer");
    expect(socket.json[0]).toEqual({ type: "start", sources: ["tab", "microphone"] });
    expect(t.latest()).toMatchObject({ phase: "live", startedAt: 1_700_000_000_000, projectName: "Payments" });
    expect(t.latest().sources.tab.status).toBe("active");
    expect(t.pipelines).toHaveLength(2);

    // A frame from the mic pipeline goes out as a binary frame with source code 0, seq 0.
    t.pipelines[1]!.events.onFrame({ pcm: new Int16Array(1600), timestampMs: 100, levelDbfs: -20 });
    const frame = new DataView(socket.binary[0]!);
    expect([frame.getUint8(0), frame.getUint8(1), frame.getUint32(4, true), frame.getUint32(8, true)]).toEqual([
      1, 0, 0, 100,
    ]);
    expect(t.latest().sources.microphone.levelDbfs).toBe(-20);

    socket.serverSend({
      type: "audio_stats",
      sources: { microphone: { state: "active", frames: 1, seconds: 0.1, gaps: 0, out_of_order: 0, level_dbfs: -20, receiving: true } },
    });
    expect(t.latest().sources.microphone.server?.receiving).toBe(true);
  });

  it("only uses the sources that were chosen", async () => {
    const t = setup();
    const socket = await startLive(t, { ...BOTH, sources: { microphone: true, tab: false } });
    expect(t.devices.getDisplayMedia).not.toHaveBeenCalled();
    expect(socket.json[0]).toEqual({ type: "start", sources: ["microphone"] });
    expect(t.latest().sources.tab.status).toBe("off");
  });

  it("fails cleanly when the microphone is blocked, releasing the tab capture", async () => {
    const t = setup({
      devices: { getUserMedia: vi.fn(async () => Promise.reject(Object.assign(new Error("x"), { name: "NotAllowedError" }))) },
    });
    await t.controller.start(BOTH);
    expect(t.latest().phase).toBe("failed");
    expect(t.latest().error).toMatch(/Microphone access is blocked/);
    expect(t.latest().sources.microphone.status).toBe("error");
    expect(t.api.create).not.toHaveBeenCalled();
    expect(t.streams[0]!.allStopped).toBe(true);
  });

  it("explains a tab shared without audio", async () => {
    const t = setup({
      devices: {
        getDisplayMedia: vi.fn(async () => {
          const { FakeStream, FakeTrack } = await import("./test-fakes");
          return new FakeStream([new FakeTrack("video")]) as unknown as MediaStream;
        }),
      },
    });
    await t.controller.start(BOTH);
    expect(t.latest().error).toMatch(/Share tab audio/);
  });

  it("ends the meeting it created if the socket is rejected before ready", async () => {
    const t = setup();
    const started = t.controller.start(BOTH);
    await vi.waitFor(() => expect(t.sockets).toHaveLength(1));
    t.sockets[0]!.serverClose(4404);
    await started;
    expect(t.latest()).toMatchObject({ phase: "failed", error: "This meeting no longer exists." });
    expect(t.api.end).toHaveBeenCalledWith("m1");
    expect(t.streams.every((s) => s.allStopped)).toBe(true);
  });

  it("requires at least one source", async () => {
    const t = setup();
    await t.controller.start({ ...BOTH, sources: { microphone: false, tab: false } });
    expect(t.latest().phase).toBe("failed");
    expect(t.devices.getUserMedia).not.toHaveBeenCalled();
  });
});

describe("LiveMeetingController during a meeting", () => {
  it("drops frames instead of queueing them while the socket is backed up", async () => {
    const t = setup();
    const socket = await startLive(t);
    const frame = () =>
      t.pipelines[0]!.events.onFrame({ pcm: new Int16Array(10), timestampMs: 0, levelDbfs: -30 });
    const sentBefore = socket.sent.length;

    socket.bufferedAmount = 1024 * 1024; // network stalled: frames piling up in the browser
    frame();
    expect(socket.sent).toHaveLength(sentBefore);
    expect(t.latest().droppedFrames).toBe(1);

    socket.bufferedAmount = 0; // drained: sending resumes
    frame();
    expect(socket.sent).toHaveLength(sentBefore + 1);
    expect(t.latest()).toMatchObject({ phase: "live", droppedFrames: 1 });
  });

  it("reconnects with a fresh ticket after an unexpected drop, dropping frames meanwhile", async () => {
    vi.useFakeTimers();
    const t = setup();
    const first = await startLive(t);

    first.serverClose(1006);
    expect(t.latest().phase).toBe("reconnecting");
    t.pipelines[0]!.events.onFrame({ pcm: new Int16Array(10), timestampMs: 0, levelDbfs: -30 });
    expect(t.latest().droppedFrames).toBe(1);

    await vi.advanceTimersByTimeAsync(500);
    expect(t.sockets).toHaveLength(2);
    const second = t.sockets[1]!;
    expect(second.url).toContain("ticket=ticket-2");
    second.open();
    second.serverSend({ type: "ready" });
    await vi.waitFor(() => expect(t.latest().phase).toBe("live"));
    expect(second.json[0]).toEqual({ type: "start", sources: ["tab", "microphone"] });
  });

  it("forgets in-progress speech and thinking when the connection drops", async () => {
    vi.useFakeTimers();
    const t = setup();
    const first = await startLive(t);
    first.serverSend({ type: "speech", source: "tab", speaking: true, utterance_id: "tab-1" });
    first.serverSend({ type: "transcript_partial", utterance_id: "tab-1", source: "tab", speaker_role: "interviewer", start_ms: 0, text: "So how" });
    first.serverSend({ type: "copilot_state", state: "thinking", turn: "So how" });

    first.serverClose(1006);
    expect(t.latest().transcript.partials).toEqual({});
    expect(t.latest().transcript.speaking.tab).toBe(false);
    expect(t.latest().answers.thinking).toBeNull();
  });

  it("closes a reconnect attempt that timed out and ignores its late ready", async () => {
    vi.useFakeTimers();
    const t = setup();
    (await startLive(t)).serverClose(1006);

    await vi.advanceTimersByTimeAsync(500);
    const slow = t.sockets[1]!;
    slow.open();
    await vi.advanceTimersByTimeAsync(10_000); // no ready in time
    expect(slow.closedWith).not.toBeNull();
    expect(t.latest().phase).toBe("reconnecting");

    await vi.advanceTimersByTimeAsync(1_000);
    expect(t.sockets).toHaveLength(3);
    const next = t.sockets[2]!;
    next.open();
    slow.serverSend({ type: "ready" }); // too late, and not this attempt's
    await vi.advanceTimersByTimeAsync(0);
    expect(t.latest().phase).toBe("reconnecting");
    next.serverSend({ type: "ready" });
    await vi.waitFor(() => expect(t.latest().phase).toBe("live"));
  });

  it("re-announces ended sources to the new connection", async () => {
    vi.useFakeTimers();
    const t = setup();
    const first = await startLive(t);
    t.pipelines[0]!.events.onEnded(); // tab sharing stopped
    first.serverClose(1006);
    await vi.advanceTimersByTimeAsync(500);
    t.sockets[1]!.open();
    t.sockets[1]!.serverSend({ type: "ready" });
    await vi.waitFor(() => expect(t.latest().phase).toBe("live"));
    expect(t.sockets[1]!.json).toContainEqual({ type: "source_state", source: "tab", state: "ended" });
  });

  it("does not reconnect when replaced by another tab", async () => {
    vi.useFakeTimers();
    const t = setup();
    const socket = await startLive(t);
    socket.serverClose(4409);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(t.sockets).toHaveLength(1);
    expect(t.latest()).toMatchObject({ phase: "failed", error: "This meeting was opened in another tab or window." });
    expect(t.streams.every((s) => s.allStopped)).toBe(true);
  });

  it("gives up after repeated failures but keeps the meeting saved", async () => {
    vi.useFakeTimers();
    const t = setup();
    (await startLive(t)).serverClose(1006);
    for (let i = 0; i < 9; i++) {
      await vi.advanceTimersByTimeAsync(10_000);
      t.sockets.at(-1)?.serverClose(1006);
    }
    expect(t.latest()).toMatchObject({ phase: "failed" });
    expect(t.latest().error).toMatch(/Lost connection/);
  });

  it("reports source state changes and can reshare the tab", async () => {
    const t = setup();
    const socket = await startLive(t);
    t.pipelines[1]!.events.onMuteChange(true);
    expect(socket.json).toContainEqual({ type: "source_state", source: "microphone", state: "muted" });
    expect(t.latest().sources.microphone.status).toBe("muted");

    t.pipelines[0]!.events.onEnded();
    expect(t.latest().sources.tab.status).toBe("ended");
    expect(socket.json).toContainEqual({ type: "source_state", source: "tab", state: "ended" });

    await t.controller.restartSource("tab");
    expect(t.devices.getDisplayMedia).toHaveBeenCalledTimes(2);
    expect(t.latest().sources.tab.status).toBe("active");
    expect(socket.json.at(-1)).toEqual({ type: "source_state", source: "tab", state: "active" });
  });

  it("goes to ended when the meeting is ended elsewhere", async () => {
    const t = setup();
    const socket = await startLive(t);
    socket.serverSend({ type: "meeting_ended" });
    await vi.waitFor(() => expect(t.latest().phase).toBe("ended"));
    expect(t.streams.every((s) => s.allStopped)).toBe(true);
  });
});

describe("LiveMeetingController stop", () => {
  it("asks the server to end the meeting and tears everything down", async () => {
    const t = setup();
    const socket = await startLive(t);
    const stopping = t.controller.stop();
    expect(socket.json.at(-1)).toEqual({ type: "stop" });
    socket.serverSend({ type: "meeting_ended" });
    await stopping;
    expect(t.latest().phase).toBe("ended");
    expect(t.api.end).not.toHaveBeenCalled();
    expect(socket.closedWith).toBe(1000);
    expect(t.pipelines.every((p) => p.stop.mock.calls.length === 1)).toBe(true);
    expect(t.streams.every((s) => s.allStopped)).toBe(true);
  });

  it("falls back to the REST end call if the server doesn't confirm", async () => {
    vi.useFakeTimers();
    const t = setup();
    await startLive(t);
    const stopping = t.controller.stop();
    await vi.advanceTimersByTimeAsync(3_000);
    await stopping;
    expect(t.api.end).toHaveBeenCalledWith("m1");
    expect(t.latest().phase).toBe("ended");
  });
});

describe("LiveMeetingController transcript", () => {
  const final = (id: string, start: number, text: string) => ({
    id,
    sequence: 0,
    source: "tab" as const,
    speaker_role: "interviewer" as const,
    start_ms: start,
    end_ms: start + 500,
    text,
    language: "en",
  });

  it("applies live transcript events", async () => {
    const t = setup();
    const socket = await startLive(t);
    socket.serverSend({ type: "speech", source: "tab", speaking: true, utterance_id: "tab-1" });
    socket.serverSend({ type: "transcript_partial", utterance_id: "tab-1", source: "tab", speaker_role: "interviewer", start_ms: 0, text: "Tell me" });
    expect(t.latest().transcript.partials["tab-1"]?.text).toBe("Tell me");
    socket.serverSend({ type: "transcript_final", utterance_id: "tab-1", segment: final("s0", 0, "Tell me about it.") });
    expect(t.latest().transcript.finals.map((s) => s.text)).toEqual(["Tell me about it."]);
    expect(t.latest().transcript.partials).toEqual({});
  });

  it("shows transcription failures as a warning, not a fatal error", async () => {
    const t = setup();
    const socket = await startLive(t);
    socket.serverSend({ type: "error", code: "transcription_failed", message: "Transcription failed (HTTP 503)." });
    expect(t.latest()).toMatchObject({ phase: "live", error: null, warning: "Transcription failed (HTTP 503)." });
  });

  it("refetches the transcript after reconnecting", async () => {
    vi.useFakeTimers();
    const t = setup();
    vi.mocked(t.api.transcript).mockResolvedValue([final("s0", 0, "Said while offline")]);
    (await startLive(t)).serverClose(1006);
    await vi.advanceTimersByTimeAsync(500);
    t.sockets[1]!.open();
    t.sockets[1]!.serverSend({ type: "ready" });
    await vi.waitFor(() => expect(t.latest().transcript.finals.map((s) => s.text)).toEqual(["Said while offline"]));
    expect(t.api.transcript).toHaveBeenCalledWith("m1");
  });
});

describe("LiveMeetingController answers", () => {
  const started = {
    id: "a1",
    meeting_id: "m1",
    question_text: "Q?",
    answer_text: "",
    status: "streaming" as const,
    missing_information: [],
    evidence: [],
    parent_answer_id: null,
    prepared_answer_id: null,
    origin: "detected" as const,
    trigger_segment_id: null,
    llm_model: "fake:v1",
    first_token_ms: null,
    total_ms: null,
    speech_to_first_token_ms: null,
    error_message: null,
    created_at: "2026-01-01T00:00:00Z",
    completed_at: null,
  };

  it("applies answer events and sends cancel requests", async () => {
    const t = setup();
    const socket = await startLive(t);
    socket.serverSend({ type: "answer_started", answer: started });
    socket.serverSend({ type: "answer_delta", answer_id: "a1", text: "Hello" });
    expect(t.latest().answers.items[0]?.answer_text).toBe("Hello");
    t.controller.cancelAnswer("a1");
    expect(socket.json.at(-1)).toEqual({ type: "answer_cancel", answer_id: "a1" });
    t.controller.ask("p99 latency?");
    expect(socket.json.at(-1)).toEqual({ type: "ask", text: "p99 latency?" });
    t.controller.answerNow();
    expect(socket.json.at(-1)).toEqual({ type: "answer_now" });
    t.controller.redoAnswer("a1", "shorter");
    expect(socket.json.at(-1)).toEqual({ type: "answer_redo", answer_id: "a1", length: "shorter" });
  });

  it("refetches answers after reconnecting", async () => {
    vi.useFakeTimers();
    const t = setup();
    vi.mocked(t.api.answers).mockResolvedValue([{ ...started, status: "completed", answer_text: "Offline answer" }]);
    (await startLive(t)).serverClose(1006);
    await vi.advanceTimersByTimeAsync(500);
    t.sockets[1]!.open();
    t.sockets[1]!.serverSend({ type: "ready" });
    await vi.waitFor(() => expect(t.latest().answers.items[0]?.answer_text).toBe("Offline answer"));
  });
});

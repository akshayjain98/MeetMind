import { vi } from "vitest";

import type { AnswerRead, MeetingRead, MeetingsApi } from "./api";
import type { MediaDevicesLike } from "./audio/capture";
import type { PipelineEvents, PipelineFactory } from "./audio/pipeline";
import type { ControllerDeps, SocketLike } from "./controller";

export class FakeTrack {
  stopped = false;
  constructor(readonly kind: "audio" | "video") {}
  stop() {
    this.stopped = true;
  }
}

export class FakeStream {
  constructor(readonly tracks: FakeTrack[]) {}
  getTracks() {
    return this.tracks;
  }
  getAudioTracks() {
    return this.tracks.filter((t) => t.kind === "audio");
  }
  getVideoTracks() {
    return this.tracks.filter((t) => t.kind === "video");
  }
  get allStopped() {
    return this.tracks.every((t) => t.stopped);
  }
}

export class FakeSocket implements SocketLike {
  binaryType: BinaryType = "blob";
  readyState = 0;
  bufferedAmount = 0;
  sent: (string | ArrayBuffer)[] = [];
  onopen: ((ev: Event) => unknown) | null = null;
  onmessage: ((ev: MessageEvent) => unknown) | null = null;
  onclose: ((ev: CloseEvent) => unknown) | null = null;
  onerror: ((ev: Event) => unknown) | null = null;
  closedWith: number | null = null;

  constructor(readonly url: string) {}

  send(data: string | ArrayBuffer) {
    this.sent.push(data);
  }
  close(code = 1000) {
    this.closedWith = code;
    this.readyState = 3;
  }
  // --- driven by tests
  open() {
    this.readyState = 1;
    this.onopen?.(new Event("open"));
  }
  serverSend(message: object) {
    this.onmessage?.({ data: JSON.stringify(message) } as MessageEvent);
  }
  serverClose(code: number, reason = "") {
    this.readyState = 3;
    this.onclose?.({ code, reason } as CloseEvent);
  }
  get json() {
    return this.sent.filter((d): d is string => typeof d === "string").map((d) => JSON.parse(d) as Record<string, unknown>);
  }
  get binary() {
    return this.sent.filter((d): d is ArrayBuffer => typeof d !== "string");
  }
}

export const MEETING: MeetingRead = {
  id: "m1",
  project_id: "p1",
  title: null,
  status: "created",
  started_at: null,
  ended_at: null,
  settings: {},
  created_at: "",
  updated_at: "",
};

export function makeRig(overrides: { devices?: Partial<MediaDevicesLike> } = {}) {
  const sockets: FakeSocket[] = [];
  const streams: FakeStream[] = [];
  const pipelines: { events: PipelineEvents; stop: ReturnType<typeof vi.fn>; offset: number }[] = [];
  const calls: string[] = [];

  const api: MeetingsApi = {
    create: vi.fn(async () => {
      calls.push("create");
      return MEETING;
    }),
    end: vi.fn(async () => ({ ...MEETING, status: "ended" as const })),
    wsTicket: vi.fn(async () => `ticket-${sockets.length + 1}`),
    transcript: vi.fn(async () => []),
    answers: vi.fn(async () => []),
    get: vi.fn(async () => MEETING),
    listAll: vi.fn(async () => []),
  };

  const devices: MediaDevicesLike = {
    getUserMedia: vi.fn(async () => {
      calls.push("mic");
      const s = new FakeStream([new FakeTrack("audio")]);
      streams.push(s);
      return s as unknown as MediaStream;
    }),
    getDisplayMedia: vi.fn(async () => {
      calls.push("tab");
      const s = new FakeStream([new FakeTrack("video"), new FakeTrack("audio")]);
      streams.push(s);
      return s as unknown as MediaStream;
    }),
    ...overrides.devices,
  };

  const createPipeline: PipelineFactory = vi.fn(async (_stream, offset, events) => {
    const stop = vi.fn(async () => undefined);
    pipelines.push({ events, stop, offset });
    return { stop };
  });

  const deps: ControllerDeps = {
    api,
    devices,
    createPipeline,
    openSocket: (url) => {
      const socket = new FakeSocket(url);
      sockets.push(socket);
      return socket;
    },
    wsBaseUrl: () => "ws://test",
    now: () => 1_000,
    wallClock: () => 1_700_000_000_000,
  };
  return { deps, api, devices, sockets, streams, pipelines, calls };
}

/** Factory for answer payloads in tests. */
export const answer = (o: Partial<AnswerRead> = {}): AnswerRead => ({
  id: "a1",
  meeting_id: "m1",
  question_text: "How did you build the ledger?",
  answer_text: "",
  status: "streaming",
  missing_information: [],
  evidence: [],
  parent_answer_id: null,
  prepared_answer_id: null,
  origin: "detected",
  trigger_segment_id: null,
  llm_model: "fake:v1",
  first_token_ms: null,
  total_ms: null,
  speech_to_first_token_ms: null,
  error_message: null,
  created_at: "2026-01-01T00:00:00Z",
  completed_at: null,
  ...o,
});

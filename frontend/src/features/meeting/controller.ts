/**
 * Live meeting orchestration, independent of React.
 *
 * Lives in a store above the routes (not inside a page component): Cache Components cleans up a
 * hidden route's effects, and capture must keep running if the user glances at another screen.
 */
import { type MediaDevicesLike, CaptureError, captureMicrophone, captureTab } from "./audio/capture";
import { SILENCE_DBFS } from "./audio/dsp";
import { type AudioSourceName, encodeAudioFrame } from "./audio/frame";
import type { AudioPipeline, PipelineFactory } from "./audio/pipeline";
import type { MeetingRead, MeetingsApi, TranscriptSegment } from "./api";
import { type TranscriptState, EMPTY_TRANSCRIPT, applyTranscriptEvent, dropLiveSpeech, mergeFinals } from "./transcript";
import { type AnswerEvent, type AnswersState, EMPTY_ANSWERS, applyAnswerEvent, mergeAnswers } from "./answers";

export type RedoLength = "shorter" | "longer";

export interface ServerSourceStats {
  state: "active" | "muted" | "ended";
  frames: number;
  seconds: number;
  gaps: number;
  out_of_order: number;
  level_dbfs: number;
  receiving: boolean;
}

type ServerEvent =
  | { type: "ready"; meeting_id: string; sources: AudioSourceName[] }
  | { type: "audio_stats"; sources: Partial<Record<AudioSourceName, ServerSourceStats>> }
  | { type: "pong" }
  | { type: "error"; code: string; message: string }
  | { type: "meeting_ended" }
  | { type: "speech"; source: AudioSourceName; speaking: boolean; utterance_id: string }
  | {
      type: "transcript_partial";
      utterance_id: string;
      source: AudioSourceName;
      speaker_role: TranscriptSegment["speaker_role"];
      start_ms: number;
      text: string;
    }
  | { type: "transcript_final"; utterance_id: string; segment: TranscriptSegment }
  | { type: "transcript_discard"; utterance_id: string }
  | AnswerEvent;

/** The subset of WebSocket the controller uses (so tests can fake it). */
export interface SocketLike {
  binaryType: BinaryType;
  readonly readyState: number;
  readonly bufferedAmount: number;
  send(data: string | ArrayBuffer): void;
  close(code?: number, reason?: string): void;
  onopen: ((ev: Event) => unknown) | null;
  onmessage: ((ev: MessageEvent) => unknown) | null;
  onclose: ((ev: CloseEvent) => unknown) | null;
  onerror: ((ev: Event) => unknown) | null;
}

const OPEN = 1;

/** Close codes after which reconnecting is pointless (see backend protocol.py). */
const TERMINAL: Record<number, string | null> = {
  1000: null,
  4400: "The connection was rejected as invalid. Please reload the page.",
  4404: "This meeting no longer exists.",
  4409: "This meeting was opened in another tab or window.",
  4410: null, // meeting ended
  4429: "Audio was sent too fast and the server closed the connection.",
};

export type Phase = "idle" | "starting" | "live" | "reconnecting" | "stopping" | "ended" | "failed";
export type SourceStatus = "off" | "starting" | "active" | "muted" | "ended" | "error";

export interface SourceView {
  enabled: boolean;
  status: SourceStatus;
  levelDbfs: number;
  server: ServerSourceStats | null;
  error: string | null;
}

export interface LiveMeetingSnapshot {
  phase: Phase;
  meeting: MeetingRead | null;
  projectName: string | null;
  sources: Record<AudioSourceName, SourceView>;
  error: string | null;
  startedAt: number | null; // epoch ms, for the elapsed timer
  droppedFrames: number;
  transcript: TranscriptState;
  answers: AnswersState;
  /** Non-fatal problem (e.g. transcription failing) to show without stopping the meeting. */
  warning: string | null;
}

export interface StartOptions {
  projectId: string;
  projectName: string;
  title: string | null;
  sources: Record<AudioSourceName, boolean>;
}

export interface ControllerDeps {
  api: MeetingsApi;
  devices: MediaDevicesLike | undefined;
  createPipeline: PipelineFactory;
  openSocket: (url: string) => SocketLike;
  wsBaseUrl: () => string;
  now: () => number; // monotonic ms (performance.now)
  wallClock: () => number; // epoch ms (Date.now)
}

const SOURCES: AudioSourceName[] = ["tab", "microphone"]; // tab first: needs fresh user activation
const READY_TIMEOUT_MS = 10_000;
const STOP_TIMEOUT_MS = 3_000;
const PING_INTERVAL_MS = 10_000;
const MAX_RECONNECTS = 8;
/**
 * Send-buffer cap (~2 s of one source's 32 KB/s PCM). When the network stalls without closing,
 * the browser queues every frame and flushes them at once on recovery; the server's per-source
 * rate limit (4 s burst, protocol.py) would close the meeting with 4429. Dropping audio past this
 * cap loses a stretch the stall already made stale, instead of the whole meeting.
 */
const MAX_BUFFERED_BYTES = 64 * 1024;

const emptySource = (): SourceView => ({
  enabled: false,
  status: "off",
  levelDbfs: SILENCE_DBFS,
  server: null,
  error: null,
});

export const INITIAL_SNAPSHOT: LiveMeetingSnapshot = {
  phase: "idle",
  meeting: null,
  projectName: null,
  sources: { microphone: emptySource(), tab: emptySource() },
  error: null,
  startedAt: null,
  droppedFrames: 0,
  transcript: EMPTY_TRANSCRIPT,
  answers: EMPTY_ANSWERS,
  warning: null,
};

export class LiveMeetingController {
  private snapshot: LiveMeetingSnapshot = INITIAL_SNAPSHOT;
  private streams: Partial<Record<AudioSourceName, MediaStream>> = {};
  private pipelines: Partial<Record<AudioSourceName, AudioPipeline>> = {};
  private seq: Record<AudioSourceName, number> = { microphone: 0, tab: 0 };
  private socket: SocketLike | null = null;
  private socketReady = false;
  private captureStart = 0;
  private pingTimer: ReturnType<typeof setInterval> | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private reconnectAttempts = 0;
  private pendingReady: { resolve: () => void; reject: (e: Error) => void } | null = null;
  private pendingStop: (() => void) | null = null;

  constructor(
    private readonly deps: ControllerDeps,
    private readonly onChange: (snapshot: LiveMeetingSnapshot) => void,
  ) {}

  getSnapshot(): LiveMeetingSnapshot {
    return this.snapshot;
  }

  get isActive(): boolean {
    return ["starting", "live", "reconnecting", "stopping"].includes(this.snapshot.phase);
  }

  async start(options: StartOptions): Promise<void> {
    if (this.isActive) return;
    const requested = SOURCES.filter((s) => options.sources[s]);
    if (requested.length === 0) {
      this.update({ phase: "failed", error: "Choose at least one audio source." });
      return;
    }
    this.reset();
    this.update({
      phase: "starting",
      projectName: options.projectName,
      sources: {
        microphone: { ...emptySource(), enabled: options.sources.microphone, status: options.sources.microphone ? "starting" : "off" },
        tab: { ...emptySource(), enabled: options.sources.tab, status: options.sources.tab ? "starting" : "off" },
      },
    });

    // 1. Media first, while the click's user activation is still valid (getDisplayMedia needs it).
    try {
      for (const source of requested) {
        this.streams[source] =
          source === "tab" ? await captureTab(this.deps.devices) : await captureMicrophone(this.deps.devices);
      }
    } catch (err) {
      this.releaseMedia();
      const capture = err instanceof CaptureError ? err : null;
      this.update({
        phase: "failed",
        error: capture?.message ?? "Couldn't start audio capture.",
        sources: capture
          ? { ...this.snapshot.sources, [capture.source]: { ...this.snapshot.sources[capture.source], status: "error", error: capture.message } }
          : this.snapshot.sources,
      });
      return;
    }

    // 2. Meeting record + live connection.
    let meeting: MeetingRead;
    try {
      meeting = await this.deps.api.create(options.projectId, options.title);
    } catch (err) {
      this.releaseMedia();
      this.update({ phase: "failed", error: errorMessage(err, "Couldn't create the meeting.") });
      return;
    }
    this.update({ meeting });

    try {
      await this.connect(requested);
    } catch (err) {
      await this.teardown();
      void this.deps.api.end(meeting.id).catch(() => undefined); // don't leave a dangling meeting
      this.update({ phase: "failed", error: errorMessage(err, "Couldn't connect to the server.") });
      return;
    }

    // 3. Audio pipelines.
    this.captureStart = this.deps.now();
    try {
      for (const source of requested) await this.startPipeline(source);
    } catch (err) {
      await this.stop();
      this.update({ phase: "failed", error: errorMessage(err, "Couldn't start audio processing.") });
      return;
    }
    this.update({ phase: "live", startedAt: this.deps.wallClock() });
  }

  async stop(): Promise<void> {
    const meeting = this.snapshot.meeting;
    if (!meeting || !this.isActive) return;
    this.update({ phase: "stopping" });
    this.clearReconnect();

    let confirmed = false;
    if (this.socket && this.socketReady) {
      confirmed = await new Promise<boolean>((resolve) => {
        const timer = setTimeout(() => resolve(false), STOP_TIMEOUT_MS);
        this.pendingStop = () => {
          clearTimeout(timer);
          resolve(true);
        };
        this.sendJson({ type: "stop" });
      });
    }
    if (!confirmed) await this.deps.api.end(meeting.id).catch(() => undefined);
    await this.teardown();
    this.update({ phase: "ended" });
  }

  /** Re-acquire a source after it ended (e.g. the user stopped tab sharing). */
  async restartSource(source: AudioSourceName): Promise<void> {
    if (!["live", "reconnecting"].includes(this.snapshot.phase)) return;
    await this.pipelines[source]?.stop();
    delete this.pipelines[source];
    this.patchSource(source, { status: "starting", error: null });
    try {
      this.streams[source] =
        source === "tab" ? await captureTab(this.deps.devices) : await captureMicrophone(this.deps.devices);
      await this.startPipeline(source);
      this.sendJson({ type: "source_state", source, state: "active" });
    } catch (err) {
      this.patchSource(source, { status: "error", error: errorMessage(err, "Couldn't restart this source.") });
    }
  }

  /** Stop generating a suggested answer. */
  cancelAnswer(answerId: string): void {
    this.sendJson({ type: "answer_cancel", answer_id: answerId });
  }

  /** Answer the interviewer's latest turn now, even if it wasn't recognised as a question. */
  answerNow(): void {
    this.sendJson({ type: "answer_now" });
  }

  /** A quick lookup typed during the meeting, answered tersely from the notes. */
  ask(text: string): void {
    this.sendJson({ type: "ask", text });
  }

  /** Answer the same question again, shorter or longer. */
  redoAnswer(answerId: string, length: RedoLength): void {
    this.sendJson({ type: "answer_redo", answer_id: answerId, length });
  }

  /** Release everything without ending the meeting (page unload, logout). */
  async dispose(): Promise<void> {
    this.clearReconnect();
    await this.teardown();
  }

  private async connect(sources: AudioSourceName[]): Promise<void> {
    const meeting = this.snapshot.meeting!;
    const ticket = await this.deps.api.wsTicket();
    const url = `${this.deps.wsBaseUrl()}/api/v1/ws/meetings/${meeting.id}?ticket=${encodeURIComponent(ticket)}`;
    const socket = this.deps.openSocket(url);
    socket.binaryType = "arraybuffer";
    this.socket = socket;
    this.socketReady = false;

    const ready = new Promise<void>((resolve, reject) => {
      this.pendingReady = { resolve, reject };
    });
    const timeout = setTimeout(
      () => this.pendingReady?.reject(new Error("The server didn't respond in time.")),
      READY_TIMEOUT_MS,
    );

    socket.onopen = () => socket.send(JSON.stringify({ type: "start", sources }));
    // A socket we gave up on (timed out) may still deliver a late "ready": ignore it.
    socket.onmessage = (event) => {
      if (socket === this.socket) this.onMessage(event);
    };
    socket.onclose = (event) => this.onClose(socket, event);
    socket.onerror = () => undefined; // onclose follows with the details

    try {
      await ready;
    } catch (err) {
      // Close it, so the server ends that session instead of letting it start late and
      // compete with the next attempt.
      if (this.socket === socket) this.socket = null;
      socket.close();
      throw err;
    } finally {
      clearTimeout(timeout);
      this.pendingReady = null;
    }
    this.socketReady = true;
    this.reconnectAttempts = 0;
    this.pingTimer = setInterval(() => this.sendJson({ type: "ping" }), PING_INTERVAL_MS);
  }

  private onMessage(event: MessageEvent): void {
    if (typeof event.data !== "string") return;
    let message: ServerEvent;
    try {
      message = JSON.parse(event.data) as ServerEvent;
    } catch {
      return;
    }
    switch (message.type) {
      case "ready":
        this.pendingReady?.resolve();
        break;
      case "audio_stats":
        for (const source of SOURCES) {
          const stats = message.sources[source];
          if (stats) this.patchSource(source, { server: stats });
        }
        break;
      case "meeting_ended":
        if (this.pendingStop) {
          this.pendingStop();
          this.pendingStop = null;
        } else {
          // Ended elsewhere (REST / another client).
          void this.teardown().then(() => this.update({ phase: "ended" }));
        }
        break;
      case "error":
        if (message.code === "transcription_failed") this.update({ warning: message.message });
        else this.update({ error: message.message });
        break;
      case "answer_started":
      case "answer_delta":
      case "answer_completed":
      case "answer_cancelled":
      case "answer_failed":
      case "question_duplicate":
      case "copilot_state":
        this.update({ answers: applyAnswerEvent(this.snapshot.answers, message) });
        break;
      case "speech":
      case "transcript_partial":
      case "transcript_final":
      case "transcript_discard":
        this.update({ transcript: applyTranscriptEvent(this.snapshot.transcript, message) });
        break;
      case "pong":
        break;
    }
  }

  private onClose(socket: SocketLike, event: CloseEvent): void {
    if (socket !== this.socket) return; // an old socket we already replaced
    this.stopPing();
    this.socket = null;
    this.socketReady = false;

    if (this.pendingReady) {
      this.pendingReady.reject(new Error(TERMINAL[event.code] ?? event.reason ?? "Connection closed."));
      return;
    }
    if (this.snapshot.phase === "stopping" || this.snapshot.phase === "ended") return;

    // Whatever was in progress belonged to this connection; the next one reports afresh.
    this.update({
      transcript: dropLiveSpeech(this.snapshot.transcript),
      answers: { ...this.snapshot.answers, thinking: null },
    });

    if (event.code in TERMINAL) {
      const message = TERMINAL[event.code];
      void this.teardown().then(() =>
        this.update(message ? { phase: "failed", error: message } : { phase: "ended" }),
      );
      return;
    }
    this.scheduleReconnect();
  }

  private scheduleReconnect(): void {
    if (this.reconnectAttempts >= MAX_RECONNECTS) {
      void this.teardown().then(() =>
        this.update({ phase: "failed", error: "Lost connection to the server. Your meeting is saved." }),
      );
      return;
    }
    const delay = Math.min(10_000, 500 * 2 ** this.reconnectAttempts);
    this.reconnectAttempts += 1;
    this.update({ phase: "reconnecting" });
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      const sources = SOURCES.filter((s) => this.snapshot.sources[s].enabled);
      this.connect(sources).then(
        () => {
          this.update({ phase: "live", error: null });
          void this.refetchTranscript();
          // Tell the new connection about sources that aren't active.
          for (const s of sources) {
            const status = this.snapshot.sources[s].status;
            if (status === "muted" || status === "ended") {
              this.sendJson({ type: "source_state", source: s, state: status });
            }
          }
        },
        () => {
          if (this.snapshot.phase === "reconnecting") this.scheduleReconnect();
        },
      );
    }, delay);
  }

  /** After a reconnect: pick up segments and answers produced while we were disconnected. */
  private async refetchTranscript(): Promise<void> {
    const meeting = this.snapshot.meeting;
    if (!meeting) return;
    try {
      const [segments, answers] = await Promise.all([
        this.deps.api.transcript(meeting.id),
        this.deps.api.answers(meeting.id),
      ]);
      this.update({
        transcript: mergeFinals(this.snapshot.transcript, segments),
        answers: mergeAnswers(this.snapshot.answers, answers),
      });
    } catch {
      // Not critical: new segments keep arriving live.
    }
  }

  private async startPipeline(source: AudioSourceName): Promise<void> {
    const stream = this.streams[source]!;
    this.pipelines[source] = await this.deps.createPipeline(stream, this.deps.now() - this.captureStart, {
      onFrame: (frame) => {
        this.patchSource(source, { levelDbfs: frame.levelDbfs });
        const seq = this.seq[source]++;
        if (
          this.socket &&
          this.socketReady &&
          this.socket.readyState === OPEN &&
          this.socket.bufferedAmount <= MAX_BUFFERED_BYTES
        ) {
          this.socket.send(encodeAudioFrame(source, seq, frame.timestampMs, frame.pcm));
        } else {
          this.update({ droppedFrames: this.snapshot.droppedFrames + 1 });
        }
      },
      onEnded: () => {
        this.patchSource(source, { status: "ended", levelDbfs: SILENCE_DBFS });
        this.sendJson({ type: "source_state", source, state: "ended" });
        void this.pipelines[source]?.stop();
        delete this.pipelines[source];
      },
      onMuteChange: (muted) => {
        this.patchSource(source, { status: muted ? "muted" : "active" });
        this.sendJson({ type: "source_state", source, state: muted ? "muted" : "active" });
      },
    });
    this.patchSource(source, { status: "active", error: null });
  }

  private sendJson(message: object): void {
    if (this.socket && this.socketReady && this.socket.readyState === OPEN) {
      this.socket.send(JSON.stringify(message));
    }
  }

  private stopPing(): void {
    if (this.pingTimer) clearInterval(this.pingTimer);
    this.pingTimer = null;
  }

  private clearReconnect(): void {
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    this.reconnectTimer = null;
  }

  private releaseMedia(): void {
    for (const stream of Object.values(this.streams)) stream?.getTracks().forEach((t) => t.stop());
    this.streams = {};
  }

  private async teardown(): Promise<void> {
    this.stopPing();
    const pipelines = Object.values(this.pipelines);
    this.pipelines = {};
    await Promise.all(pipelines.map((p) => p?.stop().catch(() => undefined)));
    this.releaseMedia();
    const socket = this.socket;
    this.socket = null;
    this.socketReady = false;
    if (socket && socket.readyState <= OPEN) socket.close(1000, "client closed");
    for (const s of SOURCES) {
      if (this.snapshot.sources[s].enabled) this.patchSource(s, { levelDbfs: SILENCE_DBFS });
    }
  }

  private reset(): void {
    this.seq = { microphone: 0, tab: 0 };
    this.reconnectAttempts = 0;
    this.snapshot = INITIAL_SNAPSHOT;
  }

  private patchSource(source: AudioSourceName, patch: Partial<SourceView>): void {
    this.update({ sources: { ...this.snapshot.sources, [source]: { ...this.snapshot.sources[source], ...patch } } });
  }

  private update(patch: Partial<LiveMeetingSnapshot>): void {
    this.snapshot = { ...this.snapshot, ...patch };
    this.onChange(this.snapshot);
  }
}

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

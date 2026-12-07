/** Live transcript state: final segments plus in-progress partials, updated from socket events. */
import type { TranscriptSegment } from "./api";
import type { AudioSourceName } from "./audio/frame";

export type SpeakerRole = TranscriptSegment["speaker_role"];

export interface PartialLine {
  utteranceId: string;
  source: AudioSourceName;
  speakerRole: SpeakerRole;
  startMs: number;
  text: string;
}

export interface TranscriptState {
  finals: TranscriptSegment[]; // sorted by start_ms, then sequence
  partials: Record<string, PartialLine>; // by utterance id
  speaking: Record<AudioSourceName, boolean>;
}

export const EMPTY_TRANSCRIPT: TranscriptState = {
  finals: [],
  partials: {},
  speaking: { microphone: false, tab: false },
};

export type TranscriptEvent =
  | { type: "speech"; source: AudioSourceName; speaking: boolean; utterance_id: string }
  | {
      type: "transcript_partial";
      utterance_id: string;
      source: AudioSourceName;
      speaker_role: SpeakerRole;
      start_ms: number;
      text: string;
    }
  | { type: "transcript_final"; utterance_id: string; segment: TranscriptSegment }
  | { type: "transcript_discard"; utterance_id: string };

const byTime = (a: TranscriptSegment, b: TranscriptSegment) => a.start_ms - b.start_ms || a.sequence - b.sequence;

function without<T>(record: Record<string, T>, key: string): Record<string, T> {
  if (!(key in record)) return record;
  const copy = { ...record };
  delete copy[key];
  return copy;
}

export function applyTranscriptEvent(state: TranscriptState, event: TranscriptEvent): TranscriptState {
  switch (event.type) {
    case "speech":
      return { ...state, speaking: { ...state.speaking, [event.source]: event.speaking } };
    case "transcript_partial":
      return {
        ...state,
        partials: {
          ...state.partials,
          [event.utterance_id]: {
            utteranceId: event.utterance_id,
            source: event.source,
            speakerRole: event.speaker_role,
            startMs: event.start_ms,
            text: event.text,
          },
        },
      };
    case "transcript_final":
      return {
        ...mergeFinals(state, [event.segment]),
        partials: without(state.partials, event.utterance_id),
      };
    case "transcript_discard":
      return { ...state, partials: without(state.partials, event.utterance_id) };
  }
}

/**
 * The connection dropped: in-progress speech belonged to it. Those utterances come back as finals
 * (or not at all), so drop their partials and the "speaking" flags rather than leave them stuck.
 */
export function dropLiveSpeech(state: TranscriptState): TranscriptState {
  return { ...state, partials: {}, speaking: { microphone: false, tab: false } };
}

/** Add segments, de-duplicated by id, keeping time order. */
export function mergeFinals(state: TranscriptState, segments: TranscriptSegment[]): TranscriptState {
  const byId = new Map(state.finals.map((s) => [s.id, s]));
  for (const segment of segments) byId.set(segment.id, segment);
  return { ...state, finals: [...byId.values()].sort(byTime) };
}

export type TranscriptLine =
  | { kind: "final"; key: string; speakerRole: SpeakerRole; startMs: number; text: string }
  | { kind: "partial"; key: string; speakerRole: SpeakerRole; startMs: number; text: string };

/** Everything to render, in time order (both speakers interleaved). */
export function transcriptLines(state: TranscriptState): TranscriptLine[] {
  const finals: TranscriptLine[] = state.finals.map((s) => ({
    kind: "final",
    key: s.id,
    speakerRole: s.speaker_role,
    startMs: s.start_ms,
    text: s.text,
  }));
  const partials: TranscriptLine[] = Object.values(state.partials).map((p) => ({
    kind: "partial",
    key: `partial-${p.utteranceId}`,
    speakerRole: p.speakerRole,
    startMs: p.startMs,
    text: p.text,
  }));
  return [...finals, ...partials].sort((a, b) => a.startMs - b.startMs);
}

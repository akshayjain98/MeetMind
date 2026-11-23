/**
 * Binary audio frame, protocol v1, byte-compatible with backend/app/realtime/protocol.py:
 *   u8 version | u8 source | u16 flags | u32 seq | u32 timestamp_ms | PCM16LE mono @16 kHz
 */
export const PROTOCOL_VERSION = 1;
export const SAMPLE_RATE = 16_000;
export const HEADER_BYTES = 12;
export const FRAME_SAMPLES = 1_600; // 100 ms

export type AudioSourceName = "microphone" | "tab";
export const SOURCE_CODES: Record<AudioSourceName, number> = { microphone: 0, tab: 1 };

export function encodeAudioFrame(
  source: AudioSourceName,
  seq: number,
  timestampMs: number,
  pcm: Int16Array,
): ArrayBuffer {
  const buffer = new ArrayBuffer(HEADER_BYTES + pcm.byteLength);
  const view = new DataView(buffer);
  view.setUint8(0, PROTOCOL_VERSION);
  view.setUint8(1, SOURCE_CODES[source]);
  view.setUint16(2, 0, true);
  view.setUint32(4, seq >>> 0, true);
  view.setUint32(8, Math.max(0, Math.round(timestampMs)) >>> 0, true);
  for (let i = 0; i < pcm.length; i++) view.setInt16(HEADER_BYTES + i * 2, pcm[i]!, true);
  return buffer;
}

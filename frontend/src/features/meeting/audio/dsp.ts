/** Streaming resampler, PCM conversion, loudness, and fixed-size framing. Pure and unit-tested. */

export const SILENCE_DBFS = -100;

/**
 * Converts a stream of mono float chunks from `inRate` to `outRate`, carrying state across chunks
 * so chunk boundaries don't click. Downsampling averages each output sample's input window (a box
 * filter, which is enough anti-aliasing for speech). Upsampling interpolates linearly.
 */
export class StreamingResampler {
  private readonly step: number; // input samples per output sample
  private carry: Float32Array = new Float32Array(0);
  private position = 0; // fractional read position into (carry + next chunk)

  constructor(
    readonly inRate: number,
    readonly outRate: number,
  ) {
    if (inRate <= 0 || outRate <= 0) throw new Error("sample rates must be positive");
    this.step = inRate / outRate;
  }

  process(chunk: Float32Array): Float32Array {
    if (this.inRate === this.outRate) return chunk.slice();
    const data = new Float32Array(this.carry.length + chunk.length);
    data.set(this.carry);
    data.set(chunk, this.carry.length);

    const out: number[] = [];
    if (this.step >= 1) {
      while (this.position + this.step <= data.length) {
        out.push(average(data, this.position, this.position + this.step));
        this.position += this.step;
      }
    } else {
      while (this.position + 1 < data.length) {
        const i = Math.floor(this.position);
        const frac = this.position - i;
        out.push(data[i]! * (1 - frac) + data[i + 1]! * frac);
        this.position += this.step;
      }
    }
    const keep = Math.floor(this.position);
    this.carry = data.slice(keep);
    this.position -= keep;
    return Float32Array.from(out);
  }
}

/** Mean of data over the fractional interval [start, end), weighting partial samples. */
function average(data: Float32Array, start: number, end: number): number {
  let sum = 0;
  let i = Math.floor(start);
  while (i < end) {
    const lo = Math.max(start, i);
    const hi = Math.min(end, i + 1);
    sum += data[i]! * (hi - lo);
    i++;
  }
  return sum / (end - start);
}

export function floatToPcm16(samples: Float32Array): Int16Array {
  const out = new Int16Array(samples.length);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]!));
    out[i] = s < 0 ? Math.round(s * 32768) : Math.round(s * 32767);
  }
  return out;
}

export function rmsDbfs(pcm: Int16Array): number {
  if (pcm.length === 0) return SILENCE_DBFS;
  let sumSquares = 0;
  for (let i = 0; i < pcm.length; i++) sumSquares += pcm[i]! * pcm[i]!;
  const rms = Math.sqrt(sumSquares / pcm.length);
  return rms === 0 ? SILENCE_DBFS : Math.max(SILENCE_DBFS, 20 * Math.log10(rms / 32768));
}

/** Accumulates samples and emits fixed-size frames. */
export class Framer {
  private buffer: Int16Array;
  private filled = 0;

  constructor(private readonly frameSamples: number) {
    this.buffer = new Int16Array(frameSamples);
  }

  push(samples: Int16Array): Int16Array[] {
    const frames: Int16Array[] = [];
    let offset = 0;
    while (offset < samples.length) {
      const take = Math.min(this.frameSamples - this.filled, samples.length - offset);
      this.buffer.set(samples.subarray(offset, offset + take), this.filled);
      this.filled += take;
      offset += take;
      if (this.filled === this.frameSamples) {
        frames.push(this.buffer);
        this.buffer = new Int16Array(this.frameSamples);
        this.filled = 0;
      }
    }
    return frames;
  }
}

/** Map dBFS to a 0–1 meter value (−60 dBFS and below reads as empty). */
export function meterLevel(dbfs: number): number {
  return Math.max(0, Math.min(1, (dbfs + 60) / 60));
}

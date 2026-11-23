import { describe, expect, it } from "vitest";

import { Framer, SILENCE_DBFS, StreamingResampler, floatToPcm16, meterLevel, rmsDbfs } from "./dsp";

const sine = (rate: number, freq: number, seconds: number, amplitude = 0.5) =>
  Float32Array.from({ length: Math.round(rate * seconds) }, (_, i) => amplitude * Math.sin((2 * Math.PI * freq * i) / rate));

const zeroCrossings = (x: Float32Array) => {
  let n = 0;
  for (let i = 1; i < x.length; i++) if ((x[i - 1]! < 0) !== (x[i]! < 0)) n++;
  return n;
};

describe("StreamingResampler", () => {
  it.each([48_000, 44_100, 8_000])("converts %i Hz to 16 kHz preserving length and pitch", (rate) => {
    const input = sine(rate, 440, 1);
    const out = new StreamingResampler(rate, 16_000).process(input);
    expect(Math.abs(out.length - 16_000)).toBeLessThanOrEqual(2);
    // 440 Hz → ~880 zero crossings per second, whatever the rate.
    expect(Math.abs(zeroCrossings(out) - 880)).toBeLessThanOrEqual(4);
  });

  it("gives the same result streamed in odd-sized chunks as in one go", () => {
    const input = sine(48_000, 300, 0.5);
    const whole = new StreamingResampler(48_000, 16_000).process(input);
    const streamer = new StreamingResampler(48_000, 16_000);
    const parts: number[] = [];
    for (let i = 0; i < input.length; i += 1_234) parts.push(...streamer.process(input.subarray(i, i + 1_234)));
    expect(parts.length).toBe(whole.length);
    parts.forEach((v, i) => expect(v).toBeCloseTo(whole[i]!, 6));
  });

  it("attenuates content above the new Nyquist frequency", () => {
    const high = new StreamingResampler(48_000, 16_000).process(sine(48_000, 12_000, 0.2));
    const peak = Math.max(...high.map(Math.abs));
    expect(peak).toBeLessThan(0.25); // a naive decimator would pass ~0.5 through as aliasing
  });

  it("passes through at equal rates", () => {
    const input = sine(16_000, 440, 0.1);
    expect(new StreamingResampler(16_000, 16_000).process(input)).toEqual(input);
  });
});

describe("pcm helpers", () => {
  it("converts and clamps floats to int16", () => {
    expect(Array.from(floatToPcm16(Float32Array.from([0, 1, -1, 2, -2, 0.5])))).toEqual([
      0, 32767, -32768, 32767, -32768, 16384,
    ]);
  });

  it("measures loudness in dBFS", () => {
    expect(rmsDbfs(new Int16Array(100))).toBe(SILENCE_DBFS);
    expect(rmsDbfs(floatToPcm16(sine(16_000, 440, 0.1, 1)))).toBeCloseTo(-3, 0);
    expect(meterLevel(-60)).toBe(0);
    expect(meterLevel(0)).toBe(1);
    expect(meterLevel(-30)).toBeCloseTo(0.5);
  });

  it("frames samples into fixed sizes across pushes", () => {
    const framer = new Framer(4);
    expect(framer.push(Int16Array.from([1, 2, 3]))).toEqual([]);
    const frames = framer.push(Int16Array.from([4, 5, 6, 7, 8, 9]));
    expect(frames.map((f) => Array.from(f))).toEqual([
      [1, 2, 3, 4],
      [5, 6, 7, 8],
    ]);
    expect(framer.push(Int16Array.from([10, 11, 12])).map((f) => Array.from(f))).toEqual([[9, 10, 11, 12]]);
  });
});

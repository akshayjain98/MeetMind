import { Framer, StreamingResampler, floatToPcm16, rmsDbfs } from "./dsp";
import { FRAME_SAMPLES, SAMPLE_RATE } from "./frame";

export interface PipelineFrame {
  pcm: Int16Array;
  /** ms since the meeting's capture clock started, so sources line up with each other. */
  timestampMs: number;
  levelDbfs: number;
}

export interface PipelineEvents {
  onFrame(frame: PipelineFrame): void;
  /** The track stopped for good: user clicked "Stop sharing", device unplugged, etc. */
  onEnded(): void;
  onMuteChange(muted: boolean): void;
}

export interface AudioPipeline {
  stop(): Promise<void>;
}

export type PipelineFactory = (
  stream: MediaStream,
  startOffsetMs: number,
  events: PipelineEvents,
) => Promise<AudioPipeline>;

export const WORKLET_URL = "/worklets/pcm-capture.js";

/**
 * MediaStream → AudioWorklet (mono float chunks) → resample to 16 kHz → PCM16 → 100 ms frames.
 * One AudioContext per source, so each can be torn down on its own (e.g. tab sharing stops).
 */
export const createWebAudioPipeline: PipelineFactory = async (stream, startOffsetMs, events) => {
  const context = new AudioContext({ latencyHint: "interactive" });
  await context.audioWorklet.addModule(WORKLET_URL);
  await context.resume(); // we're inside the user's click, so autoplay rules allow this

  const source = context.createMediaStreamSource(new MediaStream(stream.getAudioTracks()));
  const worklet = new AudioWorkletNode(context, "pcm-capture", { numberOfInputs: 1, numberOfOutputs: 1 });
  // Keep the node pulled by the graph without playing anything back (gain 0).
  const sink = context.createGain();
  sink.gain.value = 0;
  source.connect(worklet).connect(sink).connect(context.destination);

  const resampler = new StreamingResampler(context.sampleRate, SAMPLE_RATE);
  const framer = new Framer(FRAME_SAMPLES);
  let emittedSamples = 0;
  worklet.port.onmessage = (event: MessageEvent<Float32Array>) => {
    for (const pcm of framer.push(floatToPcm16(resampler.process(event.data)))) {
      events.onFrame({
        pcm,
        timestampMs: startOffsetMs + (emittedSamples * 1000) / SAMPLE_RATE,
        levelDbfs: rmsDbfs(pcm),
      });
      emittedSamples += pcm.length;
    }
  };

  const audioTrack = stream.getAudioTracks()[0];
  const onEnded = () => events.onEnded();
  const onMute = () => events.onMuteChange(true);
  const onUnmute = () => events.onMuteChange(false);
  audioTrack?.addEventListener("ended", onEnded);
  audioTrack?.addEventListener("mute", onMute);
  audioTrack?.addEventListener("unmute", onUnmute);
  // For tab capture the user may stop sharing via the browser bar; that ends the video track.
  for (const track of stream.getVideoTracks()) track.addEventListener("ended", onEnded);

  return {
    async stop() {
      worklet.port.onmessage = null;
      audioTrack?.removeEventListener("ended", onEnded);
      audioTrack?.removeEventListener("mute", onMute);
      audioTrack?.removeEventListener("unmute", onUnmute);
      for (const track of stream.getVideoTracks()) track.removeEventListener("ended", onEnded);
      stream.getTracks().forEach((t) => t.stop());
      source.disconnect();
      worklet.disconnect();
      if (context.state !== "closed") await context.close();
    },
  };
};

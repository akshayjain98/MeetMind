"""Voice-activity segmentation: turn a source's 100 ms frames into utterances.

Energy-based VAD with an adaptive noise floor:
* A frame is speech if its level is >= max(min_threshold, noise_floor + margin).
  The noise floor falls immediately to any quieter frame, but rises slowly (2 dB/s). Gaps between
  words keep pulling it back down to the real floor, while constant background noise (fan, hum)
  is absorbed within seconds and stops counting as speech. Sustained speech can't drag the floor
  up to its own level within a realistic utterance.
* An utterance starts at the first speech frame, including ~300 ms of pre-roll so onsets
  aren't clipped. It ends after `silence_ms` of non-speech, or is force-split at
  `max_utterance_ms` so long monologues still produce timely finals.
* While an utterance is in progress, an interim checkpoint is emitted every
  `interim_interval_ms` (used for partial transcripts).
* Once the speaker has been quiet for `pause_ms` (shorter than `silence_ms`), a pause is reported
  with the audio the utterance will end with if they stay quiet, byte for byte. Transcription can
  start there instead of waiting out the full silence.
* Blips shorter than `min_speech_ms` of actual speech are discarded.

Pure and synchronous; timestamps come from the frames (the client's shared capture clock).
"""

from collections import deque
from dataclasses import dataclass, field

from app.models import AudioSource
from app.realtime.audio import rms_dbfs
from app.realtime.protocol import AudioFrame


@dataclass(frozen=True)
class SegmenterConfig:
    silence_ms: int = 700
    min_speech_ms: int = 300
    max_utterance_ms: int = 15_000
    preroll_ms: int = 300
    trailing_keep_ms: int = 200
    interim_interval_ms: int = 2_000
    # 0 disables pause events. Must be below silence_ms to be any earlier than the end.
    pause_ms: int = 300
    margin_db: float = 10.0
    min_threshold_dbfs: float = -50.0
    noise_floor_init_dbfs: float = -60.0
    noise_rise_db_per_s: float = 2.0


@dataclass(frozen=True)
class SpeechStarted:
    utterance_id: str
    start_ms: int


@dataclass(frozen=True)
class InterimReady:
    utterance_id: str
    pcm: bytes
    start_ms: int
    end_ms: int


@dataclass(frozen=True)
class UtteranceEnded:
    utterance_id: str
    pcm: bytes
    start_ms: int
    end_ms: int
    discarded: bool  # too little speech to bother transcribing


@dataclass(frozen=True)
class PauseDetected:
    """The speaker went quiet. ``pcm`` is exactly what UtteranceEnded will carry if they stay
    quiet until the utterance ends."""

    utterance_id: str
    pcm: bytes
    start_ms: int
    end_ms: int


SegmentEvent = SpeechStarted | InterimReady | PauseDetected | UtteranceEnded


@dataclass
class _Utterance:
    id: str
    frames: list[AudioFrame] = field(default_factory=list)
    speech_ms: float = 0.0
    silence_run_ms: float = 0.0
    last_interim_ms: float = 0.0
    paused: bool = False  # a pause was reported for the current silence run

    @property
    def duration_ms(self) -> float:
        return sum(f.duration_ms for f in self.frames)


class UtteranceSegmenter:
    def __init__(self, source: AudioSource, config: SegmenterConfig | None = None) -> None:
        self.source = source
        self.config = config or SegmenterConfig()
        self.noise_floor = self.config.noise_floor_init_dbfs
        self._preroll: deque[AudioFrame] = deque()
        self._current: _Utterance | None = None
        self._counter = 0

    @property
    def threshold_dbfs(self) -> float:
        return max(self.config.min_threshold_dbfs, self.noise_floor + self.config.margin_db)

    @property
    def in_utterance(self) -> bool:
        return self._current is not None

    def push(self, frame: AudioFrame) -> list[SegmentEvent]:
        level = rms_dbfs(frame.pcm)
        self._update_noise(level, frame.duration_ms)
        is_speech = level >= self.threshold_dbfs
        events: list[SegmentEvent] = []

        if self._current is None:
            if not is_speech:
                self._remember_preroll(frame)
                return events
            self._counter += 1
            self._current = _Utterance(id=f"{self.source.value}-{self._counter}")
            self._current.frames.extend(self._preroll)
            self._preroll.clear()
            events.append(
                SpeechStarted(
                    self._current.id,
                    self._current.frames[0].timestamp_ms
                    if self._current.frames
                    else frame.timestamp_ms,
                )
            )

        utterance = self._current
        utterance.frames.append(frame)
        if is_speech:
            utterance.speech_ms += frame.duration_ms
            utterance.silence_run_ms = 0
            utterance.paused = False
        else:
            utterance.silence_run_ms += frame.duration_ms

        pause_ms = self.config.pause_ms
        if utterance.silence_run_ms >= self.config.silence_ms:
            events.append(self._finish(trim_silence=True))
        elif utterance.duration_ms >= self.config.max_utterance_ms:
            events.append(self._finish(trim_silence=False))
            # Speech continues: open a follow-on utterance straight away (no pre-roll).
            self._counter += 1
            self._current = _Utterance(id=f"{self.source.value}-{self._counter}")
            events.append(
                SpeechStarted(self._current.id, frame.timestamp_ms + int(frame.duration_ms))
            )
        elif (
            0 < pause_ms < self.config.silence_ms
            and utterance.silence_run_ms >= pause_ms
            and not utterance.paused
        ):
            utterance.paused = True
            if utterance.speech_ms >= self.config.min_speech_ms:  # else it'll be discarded
                pcm, start, end = _join(self._trimmed(utterance))
                events.append(PauseDetected(utterance.id, pcm, start, end))
        elif utterance.duration_ms - utterance.last_interim_ms >= self.config.interim_interval_ms:
            utterance.last_interim_ms = utterance.duration_ms
            pcm, start, end = _join(utterance.frames)
            events.append(InterimReady(utterance.id, pcm, start, end))
        return events

    def flush(self) -> list[SegmentEvent]:
        """End any utterance in progress (source muted/ended, connection closing)."""
        if self._current is None or not self._current.frames:
            self._current = None
            return []
        return [self._finish(trim_silence=True)]

    def _finish(self, *, trim_silence: bool) -> UtteranceEnded:
        utterance = self._current
        assert utterance is not None
        self._current = None
        pcm, start, end = _join(self._trimmed(utterance) if trim_silence else utterance.frames)
        return UtteranceEnded(
            utterance.id, pcm, start, end, discarded=utterance.speech_ms < self.config.min_speech_ms
        )

    def _trimmed(self, utterance: _Utterance) -> list[AudioFrame]:
        """The frames without trailing silence beyond ``trailing_keep_ms``. The same frames
        however long the silence has run, which is what lets a pause's audio match the end's."""
        frames = utterance.frames
        if utterance.silence_run_ms > self.config.trailing_keep_ms:
            excess = utterance.silence_run_ms - self.config.trailing_keep_ms
            while frames and excess >= frames[-1].duration_ms:
                excess -= frames[-1].duration_ms
                frames = frames[:-1]
        return frames

    def _update_noise(self, level: float, frame_ms: float) -> None:
        if level < self.noise_floor:
            self.noise_floor = level  # fall fast
        else:
            max_rise = self.config.noise_rise_db_per_s * frame_ms / 1000
            self.noise_floor += min(max_rise, level - self.noise_floor)  # rise slowly

    def _remember_preroll(self, frame: AudioFrame) -> None:
        self._preroll.append(frame)
        while sum(f.duration_ms for f in self._preroll) > self.config.preroll_ms:
            self._preroll.popleft()


def _join(frames: list[AudioFrame]) -> tuple[bytes, int, int]:
    if not frames:
        return b"", 0, 0
    start = frames[0].timestamp_ms
    end = frames[-1].timestamp_ms + round(frames[-1].duration_ms)
    return b"".join(f.pcm for f in frames), start, end

from app.models import AudioSource
from app.stt.segmenter import (
    InterimReady,
    SegmenterConfig,
    SpeechStarted,
    UtteranceEnded,
    UtteranceSegmenter,
)
from tests.stt.helpers import SILENCE, SPEECH, FrameFeed, noise


def run(segmenter: UtteranceSegmenter, frames: list) -> list:  # type: ignore[type-arg]
    events = []
    for frame in frames:
        events.extend(segmenter.push(frame))
    return events


def test_silence_produces_nothing() -> None:
    feed = FrameFeed()
    assert run(UtteranceSegmenter(AudioSource.TAB), feed.frames(SILENCE, 50)) == []


def test_utterance_with_preroll_and_trimmed_tail() -> None:
    feed, seg = FrameFeed(), UtteranceSegmenter(AudioSource.TAB)
    events = run(seg, feed.frames(SILENCE, 10) + feed.frames(SPEECH, 15) + feed.frames(SILENCE, 10))
    started = [e for e in events if isinstance(e, SpeechStarted)]
    ended = [e for e in events if isinstance(e, UtteranceEnded)]
    assert len(started) == 1 and len(ended) == 1
    assert started[0].utterance_id == ended[0].utterance_id == "tab-1"
    # Speech starts at 1000 ms; 300 ms of pre-roll is included.
    assert ended[0].start_ms == 700
    # Speech ends at 2500 ms; 700 ms of silence ends it, 200 ms of tail is kept.
    assert ended[0].end_ms == 2_700
    assert len(ended[0].pcm) == (2_700 - 700) * 32
    assert not ended[0].discarded
    assert not seg.in_utterance


def test_short_blip_is_discarded() -> None:
    feed = FrameFeed()
    events = run(
        UtteranceSegmenter(AudioSource.TAB), feed.frames(SPEECH, 2) + feed.frames(SILENCE, 10)
    )
    ended = [e for e in events if isinstance(e, UtteranceEnded)]
    assert len(ended) == 1 and ended[0].discarded


def test_short_pauses_do_not_split_an_utterance() -> None:
    feed = FrameFeed()
    frames = (
        feed.frames(SPEECH, 10)
        + feed.frames(SILENCE, 4)  # 400 ms pause < 700 ms
        + feed.frames(SPEECH, 10)
        + feed.frames(SILENCE, 10)
    )
    ended = [
        e for e in run(UtteranceSegmenter(AudioSource.TAB), frames) if isinstance(e, UtteranceEnded)
    ]
    assert len(ended) == 1


def test_long_speech_is_force_split_and_continues() -> None:
    feed = FrameFeed()
    seg = UtteranceSegmenter(AudioSource.TAB, SegmenterConfig(max_utterance_ms=5_000))
    events = run(seg, feed.frames(SPEECH, 120))  # 12 s of continuous speech
    ended = [e for e in events if isinstance(e, UtteranceEnded)]
    assert [e.utterance_id for e in ended] == ["tab-1", "tab-2"]
    assert ended[1].start_ms == ended[0].end_ms  # contiguous, nothing lost
    assert seg.in_utterance  # third chunk still open
    flushed = seg.flush()
    assert isinstance(flushed[0], UtteranceEnded) and flushed[0].utterance_id == "tab-3"


def test_interim_checkpoints_every_two_seconds() -> None:
    feed = FrameFeed()
    events = run(UtteranceSegmenter(AudioSource.TAB), feed.frames(SPEECH, 65))
    interims = [e for e in events if isinstance(e, InterimReady)]
    assert [e.end_ms for e in interims] == [2_000, 4_000, 6_000]
    assert all(e.utterance_id == "tab-1" for e in interims)


def test_constant_background_noise_stops_counting_as_speech() -> None:
    feed, seg = FrameFeed(), UtteranceSegmenter(AudioSource.TAB)
    hum = noise(0.05)  # about -31 dBFS: above the initial -50 dBFS threshold
    run(seg, feed.frames(hum, 150))  # 15 s of hum
    assert seg.threshold_dbfs > -31  # floor adapted upward
    assert not seg.in_utterance
    # Real speech over the hum is still detected.
    events = run(seg, feed.frames(SPEECH, 10) + feed.frames(hum, 10))
    assert any(isinstance(e, UtteranceEnded) and not e.discarded for e in events)


def test_flush_ends_speech_in_progress() -> None:
    feed, seg = FrameFeed(), UtteranceSegmenter(AudioSource.MICROPHONE)
    run(seg, feed.frames(SPEECH, 8))
    [ended] = seg.flush()
    assert isinstance(ended, UtteranceEnded) and ended.utterance_id == "microphone-1"
    assert seg.flush() == []


def test_floor_falls_back_quickly_after_noise_stops() -> None:
    feed, seg = FrameFeed(), UtteranceSegmenter(AudioSource.TAB)
    run(seg, feed.frames(noise(0.05), 150))
    run(seg, feed.frames(SILENCE, 1))
    assert seg.threshold_dbfs == -50  # back to the minimum threshold at once

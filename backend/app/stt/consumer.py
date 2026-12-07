"""Live transcription of a meeting's audio: an AudioConsumer for the meeting WebSocket."""

import asyncio
import dataclasses
import functools
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.copilot.tuning import partial_interval_ms
from app.core.logging import get_logger
from app.models import AudioSource, Meeting, Project, SpeakerRole, TranscriptSegment, UserProfile
from app.realtime.audio import EmitFn
from app.realtime.protocol import AudioFrame, SourceState
from app.realtime.registry import HandedOver
from app.schemas.settings import load_settings
from app.stt.base import Transcriber, Transcript, TranscriptionError, TranscriptionHints
from app.stt.segmenter import (
    InterimReady,
    PauseDetected,
    SegmenterConfig,
    SegmentEvent,
    SpeechStarted,
    UtteranceEnded,
    UtteranceSegmenter,
)

logger = get_logger(__name__)


def _call_on_final(
    listener: "TranscriptListener", *, segment: TranscriptSegment, speech_ended_at: float | None
) -> Awaitable[None]:
    return listener.on_final(segment, speech_ended_at=speech_ended_at)


HandOverFn = Callable[[TranscriptSegment, float | None], Awaitable[None]]


class TranscriptListener(Protocol):
    """Gets told about speech activity and finished segments (the answer copilot)."""

    async def on_speech(self, source: AudioSource, speaking: bool) -> None: ...
    async def on_final(
        self, segment: TranscriptSegment, *, speech_ended_at: float | None = None
    ) -> None:
        """``speech_ended_at``: when the VAD saw the utterance end (consumer clock, monotonic s),
        so listeners can measure latency from the moment the speaker went quiet."""
        ...


# Sources are kept separate end to end, which is what tells us who is speaking.
SPEAKER = {AudioSource.TAB: SpeakerRole.INTERVIEWER, AudioSource.MICROPHONE: SpeakerRole.USER}
MAX_VOCABULARY = 60


def segment_payload(segment: TranscriptSegment) -> dict[str, Any]:
    return {
        "id": str(segment.id),
        "sequence": segment.sequence,
        "source": segment.source.value,
        "speaker_role": segment.speaker_role.value,
        "start_ms": segment.start_ms,
        "end_ms": segment.end_ms,
        "text": segment.text,
        "language": segment.language,
    }


@dataclass
class _Early:
    """A transcription started when the speaker paused, before the utterance was known to end."""

    utterance_id: str
    pcm: bytes
    task: "asyncio.Task[Transcript]"


class TranscriptionConsumer:
    DRAIN_TIMEOUT_S = 30.0
    ERROR_REPORT_INTERVAL_S = 30.0

    def __init__(
        self,
        meeting_id: uuid.UUID,
        emit: EmitFn,
        transcriber: Transcriber,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        segmenter_config: SegmenterConfig | None = None,
        partials: bool = True,
        listener: TranscriptListener | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._listener = listener
        # Set when the connection closes but the meeting goes on: finals still being transcribed
        # go to the meeting's next connection instead of this one's (stopped) listener.
        self._handover: HandOverFn | None = None
        self._meeting_id = meeting_id
        self._emit = emit
        self._transcriber = transcriber
        self._session_factory = session_factory
        self._segmenter_config = segmenter_config or SegmenterConfig()
        self._partials_enabled = partials
        self._clock = clock
        self._hints = TranscriptionHints()
        self._next_sequence = 0
        self._segmenters: dict[AudioSource, UtteranceSegmenter] = {}
        # Finished utterances awaiting transcription, with the time their speech ended.
        self._queues: dict[AudioSource, asyncio.Queue[tuple[UtteranceEnded, float] | None]] = {}
        self._workers: dict[AudioSource, asyncio.Task[None]] = {}
        self._partial_tasks: dict[AudioSource, asyncio.Task[None]] = {}
        self._finalizing: set[str] = set()  # utterances whose final is queued: drop late partials
        # Per source, the transcription started at the latest pause (see PauseDetected).
        self._early: dict[AudioSource, _Early] = {}
        self._last_error_report = -1e9
        self._log = logger.bind(meeting_id=str(meeting_id))

    async def on_start(self, meeting_id: uuid.UUID, sources: list[AudioSource]) -> None:
        self._hints = await self._load_hints()
        self._next_sequence = await self._max_sequence() + 1
        for source in sources:
            self._segmenters[source] = UtteranceSegmenter(source, self._segmenter_config)
            self._queues[source] = asyncio.Queue()
            self._workers[source] = asyncio.create_task(
                self._final_worker(source), name=f"stt-final-{source.value}"
            )

    def hand_over_to(self, callback: "HandOverFn") -> None:
        self._handover = callback

    async def adopt(self, items: Sequence[HandedOver]) -> None:
        """Finals an earlier connection to this meeting finished after it closed: show them and
        let the listener (the copilot) act on them, as if heard here."""
        for item in items:
            segment = item.segment
            await self._emit(
                {
                    "type": "transcript_final",
                    "utterance_id": f"handover-{segment.id}",
                    "segment": segment_payload(segment),
                }
            )
            await self._notify(
                functools.partial(
                    _call_on_final, segment=segment, speech_ended_at=item.speech_ended_at
                )
            )

    async def on_audio(self, frame: AudioFrame) -> None:
        segmenter = self._segmenters.get(frame.source)
        if segmenter is not None:
            for event in segmenter.push(frame):
                await self._handle(frame.source, event)

    async def on_source_state(self, source: AudioSource, state: SourceState) -> None:
        segmenter = self._segmenters.get(source)
        if segmenter is not None and state in ("muted", "ended"):
            for event in segmenter.flush():
                await self._handle(source, event)

    async def on_stop(self, *, ended: bool) -> None:
        """Finish what was said before the connection closed, then stop the workers."""
        for source, segmenter in self._segmenters.items():
            for event in segmenter.flush():
                await self._handle(source, event)
        for queue in self._queues.values():
            queue.put_nowait(None)
        for task in self._partial_tasks.values():
            task.cancel()
        workers = list(self._workers.values())
        if workers:
            _, pending = await asyncio.wait(workers, timeout=self.DRAIN_TIMEOUT_S)
            for task in pending:
                task.cancel()
                self._log.warning("stt_drain_timeout")
        for source in list(self._early):
            self._drop_early(source)

    async def _handle(self, source: AudioSource, event: SegmentEvent) -> None:
        speaker = SPEAKER[source].value
        if isinstance(event, SpeechStarted):
            await self._emit(
                {
                    "type": "speech",
                    "source": source.value,
                    "speaker_role": speaker,
                    "speaking": True,
                    "utterance_id": event.utterance_id,
                }
            )
            await self._notify(lambda listener: listener.on_speech(source, True))
        elif isinstance(event, PauseDetected):
            # Start transcribing now: if the speaker stays quiet, this is the final transcript,
            # ready up to (silence_ms - pause_ms) sooner. Speaking again makes it moot.
            self._drop_early(source)
            task = asyncio.create_task(self._transcriber.transcribe(event.pcm, self._hints))
            task.add_done_callback(_consume_exception)
            self._early[source] = _Early(event.utterance_id, event.pcm, task)
        elif isinstance(event, InterimReady):
            if self._partials_enabled and source not in self._partial_tasks:
                self._partial_tasks[source] = asyncio.create_task(self._partial(source, event))
        elif isinstance(event, UtteranceEnded):
            await self._emit(
                {
                    "type": "speech",
                    "source": source.value,
                    "speaker_role": speaker,
                    "speaking": False,
                    "utterance_id": event.utterance_id,
                }
            )
            ended_at = self._clock()
            await self._notify(lambda listener: listener.on_speech(source, False))
            self._finalizing.add(event.utterance_id)
            # A partial still in flight is for this utterance, and its text would be dropped
            # (it's finalizing): stop waiting on it.
            stale = self._partial_tasks.pop(source, None)
            if stale is not None:
                stale.cancel()
            if event.discarded:
                self._drop_early(source)
                await self._emit({"type": "transcript_discard", "utterance_id": event.utterance_id})
            else:
                self._queues[source].put_nowait((event, ended_at))

    def _drop_early(self, source: AudioSource) -> None:
        early = self._early.pop(source, None)
        if early is not None:
            early.task.cancel()

    def _take_early(
        self, source: AudioSource, event: UtteranceEnded
    ) -> "asyncio.Task[Transcript] | None":
        """The pause's transcription, if it covers exactly this utterance's audio."""
        early = self._early.get(source)
        if early is None or early.utterance_id != event.utterance_id:
            return None
        del self._early[source]
        if early.pcm != event.pcm:  # they spoke again after the pause
            early.task.cancel()
            return None
        return early.task

    async def _partial(self, source: AudioSource, event: InterimReady) -> None:
        try:
            transcript = await self._transcriber.transcribe(event.pcm, self._hints)
            if transcript.text and event.utterance_id not in self._finalizing:
                await self._emit(
                    {
                        "type": "transcript_partial",
                        "utterance_id": event.utterance_id,
                        "source": source.value,
                        "speaker_role": SPEAKER[source].value,
                        "start_ms": event.start_ms,
                        "text": transcript.text,
                    }
                )
        except TranscriptionError:
            pass  # partials are best-effort; the final will report failures
        except asyncio.CancelledError:
            raise
        except Exception:
            self._log.exception("stt_partial_failed")
        finally:
            if self._partial_tasks.get(source) is asyncio.current_task():
                del self._partial_tasks[source]

    async def _final_worker(self, source: AudioSource) -> None:
        queue = self._queues[source]
        while (item := await queue.get()) is not None:
            event, ended_at = item
            early = self._take_early(source, event)
            try:
                transcript = None
                # Taken out of _early, nothing else cancels it: a CancelledError while awaiting
                # it is this worker being cancelled, and must propagate.
                if early is not None and not early.cancelled():
                    try:
                        transcript = await early
                        self._log.debug("stt_early_reused", utterance_id=event.utterance_id)
                    except TranscriptionError:
                        transcript = None  # transcribe again below
                if transcript is None:
                    transcript = await self._transcriber.transcribe(event.pcm, self._hints)
            except TranscriptionError as exc:
                await self._report_error(str(exc))
                await self._emit({"type": "transcript_discard", "utterance_id": event.utterance_id})
                continue
            except Exception:
                self._log.exception("stt_final_failed")
                await self._emit({"type": "transcript_discard", "utterance_id": event.utterance_id})
                continue
            if not transcript.text:
                await self._emit({"type": "transcript_discard", "utterance_id": event.utterance_id})
                continue
            try:
                segment = await self._persist(source, event, transcript.text, transcript.language)
            except Exception:
                # A DB blip loses this utterance, not the rest of the meeting.
                self._log.exception("stt_persist_failed")
                await self._report_error("Couldn't save part of the transcript.")
                await self._emit({"type": "transcript_discard", "utterance_id": event.utterance_id})
                continue
            await self._emit(
                {
                    "type": "transcript_final",
                    "utterance_id": event.utterance_id,
                    "segment": segment_payload(segment),
                }
            )
            if self._handover is not None:
                try:
                    await self._handover(segment, ended_at)
                except Exception:
                    self._log.exception("transcript_handover_failed")
            else:
                await self._notify(
                    functools.partial(_call_on_final, segment=segment, speech_ended_at=ended_at)
                )

    async def _persist(
        self, source: AudioSource, event: UtteranceEnded, text: str, language: str | None
    ) -> TranscriptSegment:
        for attempt in range(3):
            segment = TranscriptSegment(
                meeting_id=self._meeting_id,
                source=source,
                speaker_role=SPEAKER[source],
                sequence=self._next_sequence,
                start_ms=event.start_ms,
                end_ms=max(event.end_ms, event.start_ms),
                text=text,
                language=language,
            )
            self._next_sequence += 1
            async with self._session_factory() as db:
                db.add(segment)
                try:
                    await db.commit()
                    return segment
                except IntegrityError:
                    # Another connection for this meeting (takeover) wrote this sequence first.
                    await db.rollback()
                    self._next_sequence = await self._max_sequence() + 1
                    if attempt == 2:
                        raise
        raise RuntimeError("unreachable")  # pragma: no cover

    async def _max_sequence(self) -> int:
        async with self._session_factory() as db:
            value = await db.scalar(
                select(func.max(TranscriptSegment.sequence)).where(
                    TranscriptSegment.meeting_id == self._meeting_id
                )
            )
        return -1 if value is None else int(value)

    async def _load_hints(self) -> TranscriptionHints:
        """Language and spelling hints from the profile and the meeting's project. Also applies
        the user's settings to the segmenters about to be created."""
        async with self._session_factory() as db:
            row = (
                await db.execute(
                    select(Project, UserProfile)
                    .join(Meeting, Meeting.project_id == Project.id)
                    .join(UserProfile, UserProfile.id == Project.profile_id)
                    .where(Meeting.id == self._meeting_id)
                )
            ).first()
        if row is None:
            return TranscriptionHints()
        project, profile = row
        # The user's answer speed decides how often live captions refresh.
        speed = load_settings(profile.copilot_settings).answer_speed
        interval = partial_interval_ms(speed, self._segmenter_config.interim_interval_ms)
        if interval != self._segmenter_config.interim_interval_ms:
            self._segmenter_config = dataclasses.replace(
                self._segmenter_config, interim_interval_ms=interval
            )
        terms: list[str] = [project.name, *project.technologies]
        terms += [s.get("name", "") for s in profile.technical_skills]
        seen: set[str] = set()
        vocabulary = []
        for term in terms:
            term = term.strip()
            if term and len(term) <= 50 and term.casefold() not in seen:
                seen.add(term.casefold())
                vocabulary.append(term)
        language = (profile.communication_style or {}).get("language") or None
        return TranscriptionHints(language=language, vocabulary=vocabulary[:MAX_VOCABULARY])

    async def _notify(self, call: Callable[[TranscriptListener], Awaitable[None]]) -> None:
        if self._listener is None:
            return
        try:
            await call(self._listener)
        except Exception:
            self._log.exception("transcript_listener_failed")

    async def _report_error(self, message: str) -> None:
        now = self._clock()
        if now - self._last_error_report >= self.ERROR_REPORT_INTERVAL_S:
            self._last_error_report = now
            await self._emit({"type": "error", "code": "transcription_failed", "message": message})


def _consume_exception(task: "asyncio.Task[Transcript]") -> None:
    """An early transcription nobody ends up awaiting mustn't log "exception never retrieved"."""
    if not task.cancelled():
        task.exception()

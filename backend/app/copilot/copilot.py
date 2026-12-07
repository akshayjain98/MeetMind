"""The live answer copilot for one meeting connection.

Listens to final transcript segments, groups the interviewer's consecutive segments into turns,
detects questions, suppresses duplicates, and streams grounded answers. At most one answer
generates at a time: a new question cancels the previous one.

The user can also steer it: answer the latest turn now (when detection missed it or the
interviewer trailed off), redo an answer shorter or longer, or type a quick lookup. Lookups run
alongside the spoken answer instead of replacing it, and stay out of duplicate and follow-up
tracking, which is about the interviewer's questions.

When the question matches one the user prepared before the interview, that answer is served
straight away instead of being generated.

Speculation: a turn that reads like a question starts its answer while detection is still
deciding. The text is buffered, not shown. If detection confirms the same question with the same
outline, the buffer is shown and the stream continues, which saves the detection round trip.
Otherwise it's discarded and the normal path runs.
"""

import asyncio
import contextlib
import time
import uuid
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, TypeVar

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.copilot.answerer import AnswerGenerator, AnswerResult, OnDelta
from app.copilot.context import CopilotContext, build_context
from app.copilot.detector import QuestionDetector, should_answer
from app.copilot.prompts import DEFAULT_LENGTH, FORMATS, Line, step_length
from app.copilot.text import (
    guess_category,
    is_backchannel,
    looks_like_question,
    question_hash,
    similarity,
    words,
)
from app.copilot.tuning import copilot_tuning
from app.core.logging import get_logger
from app.models import (
    AIAnswer,
    AnswerOrigin,
    AnswerStatus,
    AudioSource,
    Meeting,
    Project,
    SpeakerRole,
    TranscriptSegment,
    UserProfile,
)
from app.prep.matcher import PreparedHit
from app.providers.llm import LLMError
from app.rag.retriever import RetrievedChunk
from app.realtime.audio import EmitFn
from app.realtime.protocol import (
    AnswerCancelMessage,
    AnswerNowMessage,
    AnswerRedoMessage,
    AskMessage,
    AudioFrame,
    SourceState,
)
from app.schemas.answer import AnswerRead
from app.schemas.settings import load_settings

logger = get_logger(__name__)

T = TypeVar("T")

MatchPrepared = Callable[[uuid.UUID, str], Awaitable[PreparedHit | None]]


@dataclass
class _Recent:
    question: str
    hash: str
    answer_id: uuid.UUID
    at: float


@dataclass
class _Turn:
    """The interviewer's latest substantive turn, kept so the user can ask for an answer to it."""

    question: str  # standalone rewrite when detection produced one, else the raw turn
    trigger: uuid.UUID
    history: list[Line]
    is_follow_up: bool
    category: str | None = None  # detected question type: picks the answer's outline
    answer_id: uuid.UUID | None = None  # the answer it got, or the earlier one it duplicated


@dataclass
class _Asked:
    """What an answer was generated from, so it can be redone at another length."""

    question: str
    trigger: uuid.UUID | None
    parent: uuid.UUID | None
    history: list[Line]
    length: str
    category: str | None = None


class _Speculation:
    """An answer being written before detection has confirmed it's wanted.

    Deltas are buffered until ``attach`` hands them, and every later one, to the real answer.
    """

    def __init__(self, turn: str, category: str | None) -> None:
        self.turn = turn
        self.category = category
        self.task: asyncio.Task[AnswerResult | None] | None = None
        self._parts: list[str] = []
        self._sink: OnDelta | None = None

    async def on_delta(self, text: str) -> None:
        if self._sink is None:
            self._parts.append(text)
        else:
            await self._sink(text)

    async def attach(self, sink: OnDelta) -> None:
        while self._parts:
            await sink(self._parts.pop(0))
        # No await between the emptiness check and this: no delta can slip in between.
        self._sink = sink

    def cancel(self) -> None:
        if self.task is not None:
            self.task.cancel()


def _outline(category: str | None) -> str | None:
    """Categories that share an answer shape are interchangeable for speculation."""
    return category if category in FORMATS else None


@dataclass
class _Active:
    answer_id: uuid.UUID
    task: asyncio.Task[None]


def answer_payload(answer: AIAnswer) -> dict[str, Any]:
    return AnswerRead.model_validate(answer).model_dump(mode="json")


class Copilot:
    HISTORY_LINES = 12
    DUPLICATE_WINDOW_S = 600.0
    SIMILARITY_THRESHOLD = 0.8
    # Evidence fetched for the raw turn (while detection runs) is reused when the standalone
    # rewrite didn't change what is being asked; otherwise it's fetched again for the rewrite.
    PREFETCH_REUSE_SIMILARITY = 0.6

    def __init__(
        self,
        meeting_id: uuid.UUID,
        emit: EmitFn,
        session_factory: async_sessionmaker[AsyncSession],
        detector: QuestionDetector,
        generator: AnswerGenerator,
        *,
        llm_model_id: str,
        turn_gap_ms: int = 1_500,
        clock: Callable[[], float] = time.monotonic,
        match_prepared: MatchPrepared | None = None,
        speculate: bool = True,
    ) -> None:
        self._meeting_id = meeting_id
        self._emit = emit
        self._session_factory = session_factory
        self._detector = detector
        self._generator = generator
        self._llm_model_id = llm_model_id
        self._base_turn_gap_ms = turn_gap_ms
        self._turn_gap_s = turn_gap_ms / 1000
        self._speculate_all = False  # set from the user's answer speed at start
        self._clock = clock
        self._match_prepared = match_prepared
        self._speculate = speculate
        self._context: CopilotContext | None = None
        self._history: list[Line] = []
        self._pending: list[TranscriptSegment] = []
        self._pending_ended_at: float | None = None  # when the pending turn's speech ended
        self._gap_task: asyncio.Task[None] | None = None
        self._turn_lock = asyncio.Lock()
        self._tasks: set[asyncio.Task[Any]] = set()
        self._active: _Active | None = None
        self._recent: list[_Recent] = []
        self._last_answer_id: uuid.UUID | None = None
        self._last_turn: _Turn | None = None
        self._asked: dict[uuid.UUID, _Asked] = {}
        self._lookups: dict[uuid.UUID, asyncio.Task[None]] = {}
        # Stopped (connection closing): nothing more starts. See take_unfinished.
        self._stopped = False
        self._settling: list[TranscriptSegment] = []  # the turn being detected, not answered yet
        self._seen_ids: set[uuid.UUID] = set()  # segments already taken as turns
        self._force_pending = False  # "Answer now" was pressed for the pending turn
        self._loaded_ids: set[uuid.UUID] = set()  # segments loaded into history at start
        self._log = logger.bind(meeting_id=str(meeting_id))

    async def on_start(self, meeting_id: uuid.UUID, sources: list[AudioSource]) -> None:
        # Connect to the model now, so the first question doesn't pay for the handshake.
        self._spawn(self._generator.warm_up())
        async with self._session_factory() as db:
            row = (
                await db.execute(
                    select(Project, UserProfile)
                    .join(Meeting, Meeting.project_id == Project.id)
                    .join(UserProfile, UserProfile.id == Project.profile_id)
                    .where(Meeting.id == self._meeting_id)
                )
            ).first()
            if row is not None:
                self._context = build_context(row[1], row[0])
                tuning = copilot_tuning(
                    load_settings(row[1].copilot_settings).answer_speed, self._base_turn_gap_ms
                )
                self._turn_gap_s = tuning.turn_gap_ms / 1000
                self._speculate_all = tuning.speculate_all
            # A connection that died mid-answer can leave rows STREAMING forever. Nothing streams
            # for this meeting except through this connection (a previous one is being replaced
            # and cancels its own answer), so close them out.
            await db.execute(
                update(AIAnswer)
                .where(
                    AIAnswer.meeting_id == self._meeting_id,
                    AIAnswer.status == AnswerStatus.STREAMING,
                )
                .values(status=AnswerStatus.CANCELLED, completed_at=datetime.now(UTC))
            )
            await db.commit()
            # Resume after a reconnect: recent conversation and answers.
            segments = (
                await db.scalars(
                    select(TranscriptSegment)
                    .where(TranscriptSegment.meeting_id == self._meeting_id)
                    .order_by(TranscriptSegment.start_ms.desc())
                    .limit(self.HISTORY_LINES)
                )
            ).all()
            self._history = [_line(s) for s in reversed(segments)]
            self._loaded_ids = {s.id for s in segments}
            answers = (
                await db.scalars(
                    select(AIAnswer)
                    .where(AIAnswer.meeting_id == self._meeting_id)
                    .order_by(AIAnswer.created_at.desc())
                    .limit(20)
                )
            ).all()
        if answers:
            self._last_answer_id = answers[0].id
        # Only a delivered answer makes a repeat redundant: a failed or cancelled one
        # leaves the question open, so asking again should produce a new answer.
        answers = [a for a in answers if a.status == AnswerStatus.COMPLETED]
        now_wall, now = datetime.now(UTC), self._clock()
        self._recent = [
            _Recent(
                a.question_text,
                a.question_hash,
                a.id,
                now - (now_wall - a.created_at).total_seconds(),
            )
            for a in reversed(answers)
        ]

    async def on_audio(self, frame: AudioFrame) -> None:
        return None

    async def on_source_state(self, source: AudioSource, state: SourceState) -> None:
        return None

    async def on_control(self, message: object) -> None:
        if isinstance(message, AnswerCancelMessage):
            active = self._active
            if active is not None and active.answer_id == message.answer_id:
                active.task.cancel()
            elif (lookup := self._lookups.get(message.answer_id)) is not None:
                lookup.cancel()
        # Both can wait on detection or the turn lock: run them off the socket's receive loop.
        elif isinstance(message, AnswerNowMessage):
            self._spawn(self._answer_now())
        elif isinstance(message, AnswerRedoMessage):
            step = -1 if message.length == "shorter" else 1
            self._spawn(self._redo(message.answer_id, step=step))
        elif isinstance(message, AskMessage):
            self._spawn(self._ask(message.text))

    async def _ask(self, text: str) -> None:
        """A typed lookup: answered tersely from the notes, next to whatever else is showing."""
        if self._context is None:
            return
        async with self._session_factory() as db:
            answer = AIAnswer(
                meeting_id=self._meeting_id,
                origin=AnswerOrigin.TYPED,
                question_text=text,
                question_hash=question_hash(text),
                status=AnswerStatus.STREAMING,
                llm_provider=self._llm_model_id.split(":", 1)[0],
                llm_model=self._llm_model_id,
            )
            db.add(answer)
            await db.commit()
            await db.refresh(answer)
        self._log.info("lookup_asked", answer_id=str(answer.id))
        await self._emit({"type": "answer_started", "answer": answer_payload(answer)})
        history = self._history[-self.HISTORY_LINES :]
        self._lookups[answer.id] = self._spawn(
            self._run_answer(answer.id, text, history, None, None, lookup=True)
        )

    async def _answer_now(self) -> None:
        """Answer the latest interviewer turn, whatever detection made of it."""
        if self._pending:
            # Mid-turn (waiting out the pause): don't wait any longer.
            if self._gap_task is not None:
                self._gap_task.cancel()
                self._gap_task = None
            # A trailing "okay, great" isn't what the user wants answered: settle it as usual,
            # then answer the turn before it.
            force = not is_backchannel(" ".join(seg.text for seg in self._pending))
            # If an earlier turn holds the lock, the pause's own task may take these segments
            # before this call does: the flag makes whichever call takes them answer them.
            self._force_pending = self._force_pending or force
            await self._process_turn(force=force)
            if force:
                return
        async with self._turn_lock:
            turn = self._last_turn
            if turn is None or self._context is None:
                return
            if turn.answer_id is not None and any(
                r.answer_id == turn.answer_id for r in self._recent
            ):
                # Already answered (or answering): point at it rather than paying for another.
                await self._emit(
                    {
                        "type": "question_duplicate",
                        "answer_id": str(turn.answer_id),
                        "question": turn.question,
                    }
                )
                return
            self._log.info("answer_requested")
            parent = self._last_answer_id if turn.is_follow_up else None
            hit = await self._lookup_prepared(turn.question)
            if hit is not None:
                turn.answer_id = await self._serve_prepared(
                    turn.question,
                    hit,
                    trigger=turn.trigger,
                    parent=parent,
                    history=turn.history,
                    category=turn.category,
                )
                return
            turn.answer_id = await self._start_answer(
                turn.question,
                trigger=turn.trigger,
                parent=parent,
                history=turn.history,
                category=turn.category,
            )

    async def _redo(self, answer_id: uuid.UUID, *, step: int) -> None:
        if self._context is None:
            return
        async with self._turn_lock:
            asked = self._asked.get(answer_id) or await self._load_asked(answer_id)
            if asked is None:
                return
            length = step_length(asked.length, step)
            self._log.info("answer_redo", answer_id=str(answer_id), length=length)
            await self._start_answer(
                asked.question,
                trigger=asked.trigger,
                parent=asked.parent,
                history=asked.history,
                length=length,
                category=asked.category,
            )

    async def _load_asked(self, answer_id: uuid.UUID) -> _Asked | None:
        """An answer from before a reconnect: its question, with today's conversation."""
        async with self._session_factory() as db:
            answer = await db.get(AIAnswer, answer_id)
        if (
            answer is None
            or answer.meeting_id != self._meeting_id
            or answer.origin == AnswerOrigin.TYPED  # a lookup has no spoken length to change
        ):
            return None
        return _Asked(
            answer.question_text,
            answer.trigger_segment_id,
            answer.parent_answer_id,
            self._history[-self.HISTORY_LINES :],
            self._default_length(),
        )

    def _default_length(self) -> str:
        style = self._context.style if self._context else {}
        return str(style.get("answer_length") or DEFAULT_LENGTH)

    def take_unfinished(self) -> list[TranscriptSegment]:
        """The connection is closing but the meeting goes on: stop, and give back the
        interviewer's turn that hasn't been answered yet, for the next connection to answer."""
        self._stopped = True
        segments = [*self._settling, *self._pending]
        self._settling, self._pending = [], []
        return segments

    async def on_stop(self, *, ended: bool) -> None:
        self._stopped = True
        if self._gap_task is not None:
            self._gap_task.cancel()
        if self._active is not None:
            self._active.task.cancel()
        tasks = list(self._tasks)
        for task in tasks:
            if task is not self._active_task():
                task.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=10)

    async def on_speech(self, source: AudioSource, speaking: bool) -> None:
        if self._stopped or source != AudioSource.TAB:
            return
        if speaking:
            # The interviewer is still talking: wait for the rest of the turn.
            if self._gap_task is not None:
                self._gap_task.cancel()
                self._gap_task = None
        elif self._pending and self._gap_task is None:
            self._schedule_turn(delay=self._turn_gap_s)

    async def on_final(
        self, segment: TranscriptSegment, *, speech_ended_at: float | None = None
    ) -> None:
        if self._stopped or segment.id in self._seen_ids:
            return
        self._seen_ids.add(segment.id)
        if segment.id in self._loaded_ids:
            # Handed over from an earlier connection after this one loaded it as history: it
            # arrives as a turn now, so don't keep it twice.
            self._loaded_ids.discard(segment.id)
            line = _line(segment)
            for i in range(len(self._history) - 1, -1, -1):
                if self._history[i] == line:
                    del self._history[i]
                    break
        if segment.speaker_role != SpeakerRole.INTERVIEWER:
            self._history.append(_line(segment))
            return
        self._pending.append(segment)
        self._pending_ended_at = speech_ended_at
        turn = " ".join(s.text for s in self._pending)
        # Complete-looking questions go straight away; otherwise give the interviewer a moment.
        self._schedule_turn(delay=0.0 if looks_like_question(turn) else self._turn_gap_s)

    def _schedule_turn(self, *, delay: float) -> None:
        if self._gap_task is not None:
            self._gap_task.cancel()

        async def run() -> None:
            if delay:
                await asyncio.sleep(delay)
            self._gap_task = None
            await self._process_turn()

        self._gap_task = self._spawn(run())

    async def _process_turn(self, *, force: bool = False) -> None:
        """``force``: the user asked for an answer, so skip the question and duplicate checks."""
        async with self._turn_lock:
            segments, self._pending = self._pending, []
            speech_ended_at, self._pending_ended_at = self._pending_ended_at, None
            if segments:
                force, self._force_pending = force or self._force_pending, False
            if not segments or self._context is None or self._stopped:
                return
            turn = " ".join(s.text for s in segments)
            history = self._history[-self.HISTORY_LINES :]
            self._history.extend(_line(s) for s in segments)

            # Retrieval doesn't depend on detection's verdict for most questions: start it now
            # so its embedding + vector search overlap the detection call.
            backchannel = is_backchannel(turn)
            if not backchannel:
                # Tell the user right away that the turn was heard and is being looked at:
                # until the answer starts, this is the only sign the copilot is on it.
                await self._emit({"type": "copilot_state", "state": "thinking", "turn": turn})
            handled = False  # an answer (or a pointer to an earlier one) went out
            self._settling = segments
            try:
                handled = await self._settle_turn(
                    segments, turn, history, backchannel, speech_ended_at, force=force
                )
            finally:
                self._settling = []
                if not backchannel and not handled:
                    await self._emit({"type": "copilot_state", "state": "idle"})

    async def _settle_turn(
        self,
        segments: list[TranscriptSegment],
        turn: str,
        history: list[Line],
        backchannel: bool,
        speech_ended_at: float | None,
        *,
        force: bool,
    ) -> bool:
        """Detect, then answer. True if an answer or a duplicate pointer was sent."""
        assert self._context is not None
        prefetch = (
            None
            if backchannel
            else self._spawn(self._generator.retrieve(self._context.project_id, turn))
        )
        # Same for the prepared-answer lookup (it shares the turn's embedding request).
        prepared = None if backchannel else self._spawn(self._lookup_prepared(turn))
        speculation = (
            self._start_speculation(turn, history, prefetch, prepared)
            if prefetch is not None
            and self._speculate
            and self._worth_speculating(turn)
            and self._find_duplicate(turn) is None
            else None
        )
        adopted = False
        try:
            detect_started = self._clock()
            detection = await self._detector.detect(self._context, history, turn)
            detect_ms = round((self._clock() - detect_started) * 1000)
            question = (detection.standalone_question.strip() if detection else "") or turn
            is_follow_up = bool(detection and detection.is_follow_up)
            current = _Turn(
                question,
                segments[-1].id,
                [*history, Line("Interviewer", turn)],
                is_follow_up,
                category=detection.category if detection else None,
            )
            if not backchannel:
                self._last_turn = current
            if not force and not should_answer(detection):
                return False
            hit = await self._reuse_prepared(prepared, turn, question, is_follow_up)
            adopted = (
                speculation is not None
                and hit is None
                and similarity(turn, question) >= self.PREFETCH_REUSE_SIMILARITY
                and _outline(speculation.category) == _outline(current.category)
            )
            chunks = (
                None
                if hit is not None or adopted
                else await self._reuse_prefetch(prefetch, turn, question, is_follow_up)
            )
        finally:
            if speculation is not None and not adopted:
                speculation.cancel()
            for task in (prefetch, prepared):
                # An adopted speculation may still be waiting on the evidence.
                if task is not None and not task.done() and not (adopted and task is prefetch):
                    task.cancel()
        self._log.info(
            "question_detected",
            detect_ms=detect_ms,
            prepared=hit is not None,
            speculated=speculation is not None,
            speculation_used=adopted,
            prefetch_reused=chunks is not None,
            since_speech_end_ms=_elapsed_ms(self._clock(), speech_ended_at),
        )

        if self._stopped:
            return False  # handed over to the next connection (take_unfinished)
        duplicate = None if force else self._find_duplicate(question)
        if duplicate is not None:
            if speculation is not None:
                speculation.cancel()
            current.answer_id = duplicate
            self._log.info("question_duplicate", answer_id=str(duplicate))
            await self._emit(
                {
                    "type": "question_duplicate",
                    "answer_id": str(duplicate),
                    "question": question,
                }
            )
            return True
        parent = self._last_answer_id if is_follow_up else None
        if hit is not None:
            current.answer_id = await self._serve_prepared(
                question,
                hit,
                trigger=current.trigger,
                parent=parent,
                history=current.history,
                speech_ended_at=speech_ended_at,
                category=current.category,
            )
            return True
        current.answer_id = await self._start_answer(
            question,
            trigger=current.trigger,
            parent=parent,
            history=current.history,
            chunks=chunks,
            speech_ended_at=speech_ended_at,
            category=current.category,
            speculation=speculation if adopted else None,
        )
        return True

    def _worth_speculating(self, turn: str) -> bool:
        """Start writing before detection has decided? Turns that read like a question always;
        at the fastest speed, any turn long enough to be one."""
        return looks_like_question(turn) or (self._speculate_all and len(words(turn)) >= 5)

    def _start_speculation(
        self,
        turn: str,
        history: list[Line],
        prefetch: "asyncio.Task[list[RetrievedChunk]]",
        prepared: "asyncio.Task[PreparedHit | None] | None",
    ) -> _Speculation:
        assert self._context is not None
        context = self._context
        speculation = _Speculation(turn, guess_category(turn))

        async def run() -> AnswerResult | None:
            # Shielded: if this is discarded, the normal path may still want these results.
            if prepared is not None and await asyncio.shield(prepared) is not None:
                return None  # a prepared answer will be served: nothing to write
            chunks = await asyncio.shield(prefetch)
            return await self._generator.generate(
                context,
                [*history, Line("Interviewer", turn)],
                turn,
                speculation.on_delta,
                chunks=chunks,
                category=speculation.category,
            )

        speculation.task = self._spawn(run())
        return speculation

    async def _lookup_prepared(self, text: str) -> PreparedHit | None:
        if self._match_prepared is None or self._context is None:
            return None
        hit = await self._match_prepared(self._context.project_id, text)
        if hit is not None and not hit.edited and hit.answer_style != self._context.answer_style:
            # Written in the other style (the user switched; it's being rewritten): generate.
            self._log.info("prepared_style_mismatch", prepared_id=str(hit.id))
            return None
        return hit

    async def _reuse_prepared(
        self,
        prepared: "asyncio.Task[PreparedHit | None] | None",
        turn: str,
        question: str,
        is_follow_up: bool,
    ) -> PreparedHit | None:
        """The prepared answer found for the raw turn, or for the rewrite when that differs."""
        if prepared is None:
            return None
        if is_follow_up and similarity(turn, question) < self.PREFETCH_REUSE_SIMILARITY:
            prepared.cancel()
            return await self._lookup_prepared(question)
        return await prepared

    async def _serve_prepared(
        self,
        question: str,
        hit: PreparedHit,
        *,
        trigger: uuid.UUID | None,
        parent: uuid.UUID | None,
        history: list[Line],
        speech_ended_at: float | None = None,
        category: str | None = None,
    ) -> uuid.UUID:
        """Show a prepared answer at once: recorded as a completed answer, no generation."""
        await self._cancel_active()
        now = datetime.now(UTC)
        async with self._session_factory() as db:
            answer = AIAnswer(
                meeting_id=self._meeting_id,
                trigger_segment_id=trigger,
                parent_answer_id=parent,
                prepared_answer_id=hit.id,
                question_text=question,
                question_hash=question_hash(question),
                status=AnswerStatus.COMPLETED,
                answer_text=hit.answer_text,
                missing_information=hit.missing_information,
                evidence=hit.evidence,
                llm_provider="prepared",
                llm_model="prepared",
                first_token_ms=0,
                total_ms=0,
                speech_to_first_token_ms=_elapsed_ms(self._clock(), speech_ended_at),
                completed_at=now,
            )
            db.add(answer)
            await db.commit()
            await db.refresh(answer)
        self._recent.append(_Recent(question, answer.question_hash, answer.id, self._clock()))
        self._last_answer_id = answer.id
        self._asked[answer.id] = _Asked(
            question, trigger, parent, history, self._default_length(), category
        )
        self._log.info(
            "answer_prepared",
            prepared_id=str(hit.id),
            score=hit.score,
            speech_to_first_token_ms=answer.speech_to_first_token_ms,
        )
        await self._emit({"type": "answer_completed", "answer": answer_payload(answer)})
        return answer.id

    async def _reuse_prefetch(
        self,
        prefetch: "asyncio.Task[list[RetrievedChunk]] | None",
        turn: str,
        question: str,
        is_follow_up: bool,
    ) -> list[RetrievedChunk] | None:
        """The evidence retrieved for the raw turn, if it suits the standalone question.

        A follow-up's rewrite pulls in context the turn lacked ("why that one?" → "why Redis
        for caching?"), so it needs its own search unless the wording barely changed.
        """
        if prefetch is None:
            return None
        if is_follow_up and similarity(turn, question) < self.PREFETCH_REUSE_SIMILARITY:
            return None
        return await prefetch

    def _find_duplicate(self, question: str) -> uuid.UUID | None:
        now, digest = self._clock(), question_hash(question)
        for recent in reversed(self._recent):
            if now - recent.at > self.DUPLICATE_WINDOW_S:
                continue
            if (
                recent.hash == digest
                or similarity(recent.question, question) >= self.SIMILARITY_THRESHOLD
            ):
                return recent.answer_id
        return None

    async def _start_answer(
        self,
        question: str,
        *,
        trigger: uuid.UUID | None,
        parent: uuid.UUID | None,
        history: list[Line],
        chunks: list[RetrievedChunk] | None = None,
        speech_ended_at: float | None = None,
        length: str | None = None,
        category: str | None = None,
        speculation: _Speculation | None = None,
    ) -> uuid.UUID:
        await self._cancel_active()
        async with self._session_factory() as db:
            answer = AIAnswer(
                meeting_id=self._meeting_id,
                trigger_segment_id=trigger,
                parent_answer_id=parent,
                question_text=question,
                question_hash=question_hash(question),
                status=AnswerStatus.STREAMING,
                llm_provider=self._llm_model_id.split(":", 1)[0],
                llm_model=self._llm_model_id,
            )
            db.add(answer)
            await db.commit()
            await db.refresh(answer)
        self._recent.append(_Recent(question, answer.question_hash, answer.id, self._clock()))
        self._last_answer_id = answer.id
        self._asked[answer.id] = _Asked(
            question, trigger, parent, history, length or self._default_length(), category
        )
        await self._emit({"type": "answer_started", "answer": answer_payload(answer)})
        task = self._spawn(
            self._run_answer(
                answer.id,
                question,
                history,
                chunks,
                speech_ended_at,
                length,
                category=category,
                speculation=speculation,
            )
        )
        self._active = _Active(answer.id, task)
        return answer.id

    async def _run_answer(
        self,
        answer_id: uuid.UUID,
        question: str,
        history: list[Line],
        chunks: list[RetrievedChunk] | None,
        speech_ended_at: float | None,
        length: str | None = None,
        *,
        lookup: bool = False,
        category: str | None = None,
        speculation: _Speculation | None = None,
    ) -> None:
        assert self._context is not None
        parts: list[str] = []
        speech_to_first_token_ms: int | None = None

        async def on_delta(text: str) -> None:
            nonlocal speech_to_first_token_ms
            if not parts:
                speech_to_first_token_ms = _elapsed_ms(self._clock(), speech_ended_at)
            parts.append(text)
            await self._emit({"type": "answer_delta", "answer_id": str(answer_id), "text": text})

        try:
            if speculation is not None and speculation.task is not None:
                # Already being written: show what's buffered, then keep streaming.
                await speculation.attach(on_delta)
                speculated = await speculation.task
                if speculated is None:
                    raise LLMError("The early answer was dropped.")
                result = speculated
            else:
                result = await self._generator.generate(
                    self._context,
                    history,
                    question,
                    on_delta,
                    chunks=chunks,
                    length=length,
                    lookup=lookup,
                    category=category,
                )
        except asyncio.CancelledError:
            if speculation is not None:
                speculation.cancel()
            await self._finish_shielded(
                answer_id,
                AnswerStatus.CANCELLED,
                text="".join(parts).strip(),
                speech_to_first_token_ms=speech_to_first_token_ms,
            )
            raise
        except LLMError as exc:
            await self._finish_shielded(
                answer_id,
                AnswerStatus.FAILED,
                text="".join(parts),
                error=str(exc),
                speech_to_first_token_ms=speech_to_first_token_ms,
            )
            return
        except Exception:
            self._log.exception("answer_generation_failed")
            await self._finish_shielded(
                answer_id,
                AnswerStatus.FAILED,
                text="".join(parts),
                error="Answer generation failed.",
                speech_to_first_token_ms=speech_to_first_token_ms,
            )
            return
        finally:
            if self._active is not None and self._active.answer_id == answer_id:
                self._active = None
            self._lookups.pop(answer_id, None)
        await self._finish_shielded(
            answer_id,
            AnswerStatus.COMPLETED,
            text=result.text,
            missing=result.missing_information,
            evidence=result.evidence,
            first_token_ms=result.first_token_ms,
            total_ms=result.total_ms,
            speech_to_first_token_ms=speech_to_first_token_ms,
        )

    async def _finish_shielded(
        self, answer_id: uuid.UUID, status: AnswerStatus, **kwargs: Any
    ) -> None:
        """Record the answer's final state even if cancelled again meanwhile.

        A second cancel (a new question, the user's dismiss, or stop) landing mid-write
        would otherwise leave the row STREAMING with no closing event. Cancellation is
        re-raised once the write is done.
        """
        write = asyncio.create_task(self._finish(answer_id, status, **kwargs))
        cancelled = False
        while not write.done():
            try:
                await asyncio.shield(write)
            except asyncio.CancelledError:
                cancelled = True
        write.result()  # surface a failed write
        if cancelled:
            raise asyncio.CancelledError

    async def _finish(
        self,
        answer_id: uuid.UUID,
        status: AnswerStatus,
        *,
        text: str,
        missing: list[str] | None = None,
        evidence: list[dict[str, Any]] | None = None,
        first_token_ms: int | None = None,
        total_ms: int | None = None,
        speech_to_first_token_ms: int | None = None,
        error: str | None = None,
    ) -> None:
        if status != AnswerStatus.COMPLETED:
            # The question is still open: a repeat should get a fresh answer, not "duplicate".
            self._recent = [r for r in self._recent if r.answer_id != answer_id]
        async with self._session_factory() as db:
            answer = await db.get(AIAnswer, answer_id)
            if answer is None:
                return
            answer.status = status
            answer.answer_text = text
            answer.missing_information = missing or []
            answer.evidence = evidence or []
            answer.first_token_ms = first_token_ms
            answer.total_ms = total_ms
            answer.speech_to_first_token_ms = speech_to_first_token_ms
            answer.error_message = error
            answer.completed_at = datetime.now(UTC)
            await db.commit()
            await db.refresh(answer)
        kind = {
            AnswerStatus.COMPLETED: "answer_completed",
            AnswerStatus.CANCELLED: "answer_cancelled",
            AnswerStatus.FAILED: "answer_failed",
        }[status]
        await self._emit({"type": kind, "answer": answer_payload(answer)})
        self._log.info(
            "answer_finished",
            status=status.value,
            first_token_ms=first_token_ms,
            total_ms=total_ms,
            speech_to_first_token_ms=speech_to_first_token_ms,
        )

    async def _cancel_active(self) -> None:
        active, self._active = self._active, None
        if active is not None and not active.task.done():
            active.task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await active.task

    def _active_task(self) -> asyncio.Task[None] | None:
        return self._active.task if self._active else None

    def _spawn(self, coro: Coroutine[Any, Any, T]) -> asyncio.Task[T]:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task


def _elapsed_ms(now: float, since: float | None) -> int | None:
    return None if since is None else max(0, round((now - since) * 1000))


def _line(segment: TranscriptSegment) -> Line:
    if segment.speaker_role == SpeakerRole.INTERVIEWER:
        return Line("Interviewer", segment.text)
    return Line("You", segment.text)

"""Copilot orchestration against the real database (fake LLM, stub retrieval)."""

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.copilot.answerer import AnswerGenerator
from app.copilot.copilot import Copilot, MatchPrepared
from app.copilot.detector import QuestionDetector
from app.copilot.prompts import LOOKUP_SYSTEM, Detection
from app.models import (
    AIAnswer,
    AnswerOrigin,
    AnswerStatus,
    AudioSource,
    Meeting,
    PreparedAnswer,
    PreparedOrigin,
    PreparedStatus,
    Project,
    SpeakerRole,
    TranscriptSegment,
    UserProfile,
)
from app.prep.matcher import PreparedMatcher
from app.providers.embeddings.cache import CachedQueryEmbedder
from app.providers.embeddings.hashing import HashingEmbeddingProvider
from app.providers.llm import LLMError
from app.providers.llm.fake import FakeLLM, T
from app.rag.retriever import RetrievedChunk
from app.realtime.protocol import (
    AnswerCancelMessage,
    AnswerNowMessage,
    AnswerRedoMessage,
    AskMessage,
)

pytestmark = pytest.mark.integration


class FailOnceLLM(FakeLLM):
    """Streams fail the first time (e.g. a provider 503), then work."""

    def __init__(self) -> None:
        super().__init__()
        self.failures = 1

    async def stream_text(self, *, system: str, prompt: str) -> AsyncIterator[str]:
        if self.failures:
            self.failures -= 1
            raise LLMError("Provider unavailable (HTTP 503).")
        async for chunk in super().stream_text(system=system, prompt=prompt):
            yield chunk


class RewritingLLM(FakeLLM):
    """Detection resolves "Why that one?" into a standalone follow-up, as the real model does."""

    REWRITE = "Why did you choose Postgres for the ledger?"

    def __init__(self) -> None:
        super().__init__()
        self.warm_ups = 0

    async def warm_up(self) -> None:
        self.warm_ups += 1

    async def generate_json(self, *, system: str, prompt: str, schema: type[T]) -> T:
        if "<turn>Why that one?</turn>" in prompt:
            self.json_calls.append(prompt)
            return schema.model_validate(
                Detection(
                    is_question=True,
                    category="project",
                    standalone_question=self.REWRITE,
                    is_follow_up=True,
                ).model_dump()
            )
        return await super().generate_json(system=system, prompt=prompt, schema=schema)


class Emitted:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def __call__(self, event: dict[str, Any]) -> None:
        self.events.append(event)

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [e for e in self.events if e["type"] == kind]


async def wait_for(condition: Callable[[], bool], wait_s: float = 3.0) -> None:
    """Poll a condition on emitted events (the copilot's work happens in background tasks)."""
    async with asyncio.timeout(wait_s):
        while not condition():  # noqa: ASYNC110 - polling plain state, no event to wait on
            await asyncio.sleep(0.01)


class Rig:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        meeting_id: uuid.UUID,
        llm: FakeLLM,
        match_prepared: MatchPrepared | None = None,
    ) -> None:
        self.factory = factory
        self.meeting_id = meeting_id
        self.llm = llm
        self.emitted = Emitted()
        self.sequence = 0
        self.queries: list[str] = []

        async def retrieve(project_id: uuid.UUID, query: str) -> list[RetrievedChunk]:
            self.queries.append(query)
            return []

        self.copilot = Copilot(
            meeting_id,
            self.emitted,
            factory,
            QuestionDetector(llm),
            AnswerGenerator(llm, retrieve),
            llm_model_id=llm.model_id,
            turn_gap_ms=80,
            match_prepared=match_prepared,
        )

    async def say(
        self,
        text: str,
        role: SpeakerRole = SpeakerRole.INTERVIEWER,
        *,
        speech_ended_at: float | None = None,
    ) -> TranscriptSegment:
        async with self.factory() as db:
            segment = TranscriptSegment(
                meeting_id=self.meeting_id,
                source=AudioSource.TAB
                if role == SpeakerRole.INTERVIEWER
                else AudioSource.MICROPHONE,
                speaker_role=role,
                sequence=self.sequence,
                start_ms=self.sequence * 1000,
                end_ms=self.sequence * 1000 + 900,
                text=text,
            )
            self.sequence += 1
            db.add(segment)
            await db.commit()
        await self.copilot.on_final(segment, speech_ended_at=speech_ended_at)
        return segment

    async def answers(self) -> list[AIAnswer]:
        async with self.factory() as db:
            return list((await db.scalars(select(AIAnswer).order_by(AIAnswer.created_at))).all())


async def make_rig(
    engine: AsyncEngine,
    llm: FakeLLM,
    *,
    embedder: HashingEmbeddingProvider | None = None,
    settings: dict[str, Any] | None = None,
) -> Rig:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        meeting = Meeting(
            project=Project(
                profile=UserProfile(
                    username="alice",
                    password_hash="x",
                    full_name="Alice",
                    copilot_settings=settings or {},
                ),
                name="Ledger",
                overview="Card payments for merchants. Built in 2022.",
            )
        )
        db.add(meeting)
        await db.commit()
    matcher = (
        PreparedMatcher(factory, CachedQueryEmbedder(embedder), min_score=0.87)
        if embedder is not None
        else None
    )
    rig = Rig(factory, meeting.id, llm, matcher.match if matcher else None)
    await rig.copilot.on_start(meeting.id, [AudioSource.TAB, AudioSource.MICROPHONE])
    return rig


@pytest.fixture
async def rig(engine: AsyncEngine, clean_db: None) -> Rig:
    return await make_rig(engine, FakeLLM())


async def test_question_gets_a_streamed_persisted_answer(rig: Rig) -> None:
    trigger = await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))

    started = rig.emitted.of("answer_started")[0]["answer"]
    assert started["question_text"] == "How did you build the ledger?"
    assert started["status"] == "streaming"
    deltas = "".join(e["text"] for e in rig.emitted.of("answer_delta"))
    completed = rig.emitted.of("answer_completed")[0]["answer"]
    assert deltas.strip() == completed["answer_text"] == "Sure. Card payments for merchants."
    assert completed["status"] == "completed"

    [answer] = await rig.answers()
    assert answer.status is AnswerStatus.COMPLETED
    assert answer.trigger_segment_id == trigger.id
    assert answer.llm_model == "fake:v1"
    assert answer.first_token_ms is not None and answer.total_ms is not None
    assert answer.completed_at is not None
    assert answer.speech_to_first_token_ms is None  # no speech timing given


async def test_latency_is_measured_from_the_end_of_speech(rig: Rig) -> None:
    # The interviewer went quiet 0.5 s ago (VAD silence + transcription time).
    await rig.say("How did you build the ledger?", speech_ended_at=time.monotonic() - 0.5)
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))

    [answer] = await rig.answers()
    assert answer.speech_to_first_token_ms is not None
    assert 500 <= answer.speech_to_first_token_ms < 5_000
    assert answer.first_token_ms is not None
    assert answer.speech_to_first_token_ms > answer.first_token_ms  # covers more than generation
    completed = rig.emitted.of("answer_completed")[0]["answer"]
    assert completed["speech_to_first_token_ms"] == answer.speech_to_first_token_ms


async def test_meeting_start_warms_up_the_model(engine: AsyncEngine, clean_db: None) -> None:
    llm = RewritingLLM()
    await make_rig(engine, llm)
    await wait_for(lambda: llm.warm_ups == 1)


async def test_evidence_is_retrieved_once_during_detection(rig: Rig) -> None:
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    # Fetched for the raw turn while detection ran, then reused for the answer.
    assert rig.queries == ["How did you build the ledger?"]


async def test_rewritten_follow_up_is_retrieved_again(engine: AsyncEngine, clean_db: None) -> None:
    rig = await make_rig(engine, RewritingLLM())
    await rig.say("Why that one?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    # The raw turn has nothing to search on: the answer's evidence comes from the rewrite. (The
    # raw-turn prefetch may or may not have started before detection returned; it's discarded.)
    assert rig.queries[-1] == RewritingLLM.REWRITE
    assert set(rig.queries) <= {"Why that one?", RewritingLLM.REWRITE}
    [answer] = await rig.answers()
    assert answer.question_text == RewritingLLM.REWRITE


async def test_statements_and_backchannels_are_ignored(rig: Rig) -> None:
    await rig.say("Okay, great.")
    await rig.say("We use Kafka a lot here too.")
    await asyncio.sleep(0.3)
    assert rig.emitted.of("answer_started") == []
    assert await rig.answers() == []


async def test_the_ui_hears_about_a_turn_before_its_answer(rig: Rig) -> None:
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    kinds = [e["type"] for e in rig.emitted.events]
    assert kinds.index("copilot_state") < kinds.index("answer_started")
    [state] = rig.emitted.of("copilot_state")  # the answer itself ends "thinking"
    assert state == {
        "type": "copilot_state",
        "state": "thinking",
        "turn": "How did you build the ledger?",
    }


async def test_a_turn_that_needs_no_answer_goes_back_to_idle(rig: Rig) -> None:
    await rig.say("Okay, great.")  # backchannel: not even "thinking"
    await asyncio.sleep(0.2)
    assert rig.emitted.of("copilot_state") == []
    await rig.say("We use Kafka a lot here too.")
    await wait_for(lambda: len(rig.emitted.of("copilot_state")) == 2)
    assert [e["state"] for e in rig.emitted.of("copilot_state")] == ["thinking", "idle"]


async def test_answer_speed_setting_tunes_the_copilot(engine: AsyncEngine, clean_db: None) -> None:
    careful = await make_rig(engine, FakeLLM(), settings={"answer_speed": "careful"})
    assert careful.copilot._turn_gap_s == 2.0  # waits longer for the interviewer to finish
    assert not careful.copilot._speculate_all


async def test_fastest_speed_writes_early_for_any_substantive_turn(
    engine: AsyncEngine, clean_db: None
) -> None:
    rig = await make_rig(engine, FakeLLM(), settings={"answer_speed": "fastest"})
    assert rig.copilot._turn_gap_s == 0.08  # never slower than the server's own setting
    # Doesn't read like a question, so only the fastest speed starts writing during detection.
    statement = "Your notes say the ledger handles card payments for merchants"
    assert rig.copilot._worth_speculating(statement)
    assert not rig.copilot._worth_speculating("Sounds good to me")  # too short to be one


async def test_balanced_speed_writes_early_only_for_question_like_turns(rig: Rig) -> None:
    assert not rig.copilot._worth_speculating(
        "Your notes say the ledger handles card payments for merchants"
    )
    assert rig.copilot._worth_speculating("What's the ledger built on")


async def test_answers_are_scripts_to_read_aloud_by_default(rig: Rig) -> None:
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    assert "more sentences" in rig.llm.stream_calls[-1]


async def test_turn_fragments_are_joined(rig: Rig) -> None:
    await rig.say("We moved everything to event sourcing last year.")
    await rig.say("How did you handle ordering in your project?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    [answer] = await rig.answers()
    assert answer.question_text == (
        "We moved everything to event sourcing last year. "
        "How did you handle ordering in your project?"
    )


async def test_interviewer_still_speaking_delays_the_turn(rig: Rig) -> None:
    await rig.say("That is a really interesting background.")  # not a question: waits for the gap
    await rig.copilot.on_speech(AudioSource.TAB, True)  # ...but they keep talking
    await asyncio.sleep(0.2)
    assert rig.llm.json_calls == []
    await rig.copilot.on_speech(AudioSource.TAB, False)
    await wait_for(lambda: len(rig.llm.json_calls) == 1)


async def test_logistics_are_not_answered(rig: Rig) -> None:
    await rig.say("Can you hear me okay?")
    await wait_for(lambda: len(rig.llm.json_calls) == 1)
    await asyncio.sleep(0.1)
    assert rig.emitted.of("answer_started") == []


async def test_candidate_speech_is_context_not_a_trigger(rig: Rig) -> None:
    await rig.say("What is your favourite database?", role=SpeakerRole.USER)
    await asyncio.sleep(0.2)
    assert rig.llm.json_calls == []
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    assert "You: What is your favourite database?" in rig.llm.json_calls[0]


async def test_duplicates_are_suppressed(rig: Rig) -> None:
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    first = rig.emitted.of("answer_started")[0]["answer"]["id"]
    await rig.say("So how did you build the ledger")
    await wait_for(lambda: bool(rig.emitted.of("question_duplicate")))
    assert rig.emitted.of("question_duplicate")[0]["answer_id"] == first
    assert len(await rig.answers()) == 1


async def test_follow_up_links_to_previous_answer(rig: Rig) -> None:
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: len(rig.emitted.of("answer_completed")) == 1)
    await rig.say("Why did you choose that approach?")
    await wait_for(lambda: len(rig.emitted.of("answer_completed")) == 2)
    first, second = await rig.answers()
    assert second.parent_answer_id == first.id


async def test_new_question_cancels_the_answer_in_progress(rig: Rig) -> None:
    rig.llm._delay = 0.05  # slow stream
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_delta")))
    await rig.say("What was the hardest bug you fixed?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")), wait_s=10)

    cancelled = rig.emitted.of("answer_cancelled")
    assert len(cancelled) == 1
    first, second = await rig.answers()
    assert first.status is AnswerStatus.CANCELLED
    assert first.answer_text  # partial text kept
    assert second.status is AnswerStatus.COMPLETED


async def test_user_can_cancel(rig: Rig) -> None:
    rig.llm._delay = 0.05
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_delta")))
    answer_id = uuid.UUID(rig.emitted.of("answer_started")[0]["answer"]["id"])
    await rig.copilot.on_control(AnswerCancelMessage(type="answer_cancel", answer_id=answer_id))
    await wait_for(lambda: bool(rig.emitted.of("answer_cancelled")))
    [answer] = await rig.answers()
    assert answer.status is AnswerStatus.CANCELLED


async def test_stop_cancels_and_records_the_active_answer(rig: Rig) -> None:
    rig.llm._delay = 0.05
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_delta")))
    await rig.copilot.on_stop(ended=True)
    [answer] = await rig.answers()
    assert answer.status is AnswerStatus.CANCELLED


async def test_reconnect_remembers_recent_answers(rig: Rig) -> None:
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    await rig.copilot.on_stop(ended=False)

    second = Rig(rig.factory, rig.meeting_id, FakeLLM())
    second.sequence = rig.sequence
    await second.copilot.on_start(rig.meeting_id, [AudioSource.TAB])
    await second.say("How did you build the ledger?")
    await wait_for(lambda: bool(second.emitted.of("question_duplicate")))
    # History was reloaded too.
    assert "Interviewer: How did you build the ledger?" in second.llm.json_calls[0]


async def test_a_failed_answer_does_not_block_asking_again(
    engine: AsyncEngine, clean_db: None
) -> None:
    rig = await make_rig(engine, FailOnceLLM())
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_failed")))
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    assert rig.emitted.of("question_duplicate") == []
    assert [a.status for a in await rig.answers()] == [
        AnswerStatus.FAILED,
        AnswerStatus.COMPLETED,
    ]


async def test_a_dismissed_answer_does_not_block_asking_again(rig: Rig) -> None:
    rig.llm._delay = 0.05
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_delta")))
    answer_id = uuid.UUID(rig.emitted.of("answer_started")[0]["answer"]["id"])
    await rig.copilot.on_control(AnswerCancelMessage(type="answer_cancel", answer_id=answer_id))
    await wait_for(lambda: bool(rig.emitted.of("answer_cancelled")))
    rig.llm._delay = 0.0
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    assert rig.emitted.of("question_duplicate") == []


async def test_cancel_then_stop_still_records_the_cancellation(rig: Rig) -> None:
    rig.llm._delay = 0.05
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_delta")))
    answer_id = uuid.UUID(rig.emitted.of("answer_started")[0]["answer"]["id"])
    # The dismiss and the disconnect land together: the second cancel hits the first's DB write.
    await rig.copilot.on_control(AnswerCancelMessage(type="answer_cancel", answer_id=answer_id))
    await asyncio.sleep(0)
    await rig.copilot.on_stop(ended=True)
    [answer] = await rig.answers()
    assert answer.status is AnswerStatus.CANCELLED
    assert len(rig.emitted.of("answer_cancelled")) == 1


async def test_reconnect_closes_out_orphaned_and_failed_answers(rig: Rig) -> None:
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    async with rig.factory() as db:
        # A crash mid-answer left one STREAMING; another failed.
        for question, status in [
            ("What was the hardest bug?", AnswerStatus.STREAMING),
            ("How did you test it?", AnswerStatus.FAILED),
        ]:
            db.add(
                AIAnswer(
                    meeting_id=rig.meeting_id,
                    question_text=question,
                    question_hash=question,
                    status=status,
                    llm_provider="fake",
                    llm_model="fake:v1",
                )
            )
        await db.commit()

    second = Rig(rig.factory, rig.meeting_id, FakeLLM())
    second.sequence = rig.sequence
    await second.copilot.on_start(rig.meeting_id, [AudioSource.TAB])
    statuses = {a.question_text: a.status for a in await second.answers()}
    assert statuses["What was the hardest bug?"] is AnswerStatus.CANCELLED

    await second.say("How did you test it?")  # failed before: answered now
    await wait_for(lambda: bool(second.emitted.of("answer_completed")))
    await second.say("How did you build the ledger?")  # completed before: still a duplicate
    await wait_for(lambda: bool(second.emitted.of("question_duplicate")))


ANSWER_NOW = AnswerNowMessage(type="answer_now")


async def test_answer_now_answers_a_turn_detection_skipped(rig: Rig) -> None:
    await rig.say("Your ledger architecture sounds interesting")  # a statement: not answered
    await wait_for(lambda: len(rig.llm.json_calls) == 1)
    await asyncio.sleep(0.1)
    assert rig.emitted.of("answer_started") == []

    await rig.copilot.on_control(ANSWER_NOW)
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    [answer] = await rig.answers()
    assert answer.question_text == "Your ledger architecture sounds interesting"
    assert len(rig.llm.json_calls) == 1  # detection isn't repeated


async def test_answer_now_skips_the_pause_mid_turn(engine: AsyncEngine, clean_db: None) -> None:
    rig = await make_rig(engine, FakeLLM())
    rig.copilot._turn_gap_s = 30  # the turn would otherwise wait a long time
    await rig.say("So the ledger design")  # trailing off: waits out the pause
    await asyncio.sleep(0.05)
    assert rig.llm.json_calls == []
    await rig.copilot.on_control(ANSWER_NOW)
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    [answer] = await rig.answers()
    assert answer.question_text == "So the ledger design"


async def test_answer_now_ignores_a_trailing_backchannel(rig: Rig) -> None:
    await rig.say("Tell me about the ledger architecture")
    await wait_for(lambda: len(rig.llm.json_calls) == 1)
    rig.copilot._turn_gap_s = 30
    await rig.say("Okay.")
    await rig.copilot.on_control(ANSWER_NOW)
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    [answer] = await rig.answers()
    assert answer.question_text == "Tell me about the ledger architecture"


async def test_answer_now_on_an_answered_turn_points_at_its_answer(rig: Rig) -> None:
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    await rig.copilot.on_control(ANSWER_NOW)
    await wait_for(lambda: bool(rig.emitted.of("question_duplicate")))
    [answer] = await rig.answers()
    assert rig.emitted.of("question_duplicate")[0]["answer_id"] == str(answer.id)


async def test_answer_now_with_nothing_said_does_nothing(rig: Rig) -> None:
    await rig.copilot.on_control(ANSWER_NOW)
    await asyncio.sleep(0.1)
    assert rig.emitted.events == []


async def test_redo_answers_again_at_another_length(rig: Rig) -> None:
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    first = uuid.UUID(rig.emitted.of("answer_started")[0]["answer"]["id"])

    await rig.copilot.on_control(
        AnswerRedoMessage(type="answer_redo", answer_id=first, length="shorter")
    )
    await wait_for(lambda: len(rig.emitted.of("answer_completed")) == 2)
    second = uuid.UUID(rig.emitted.of("answer_started")[1]["answer"]["id"])
    assert "length: short (" in rig.llm.stream_calls[-1]  # one step below the default (brief)

    # Shorter again stays at the bottom of the scale; longer from there goes back up.
    await rig.copilot.on_control(
        AnswerRedoMessage(type="answer_redo", answer_id=second, length="longer")
    )
    await wait_for(lambda: len(rig.emitted.of("answer_completed")) == 3)
    assert "length: brief (" in rig.llm.stream_calls[-1]
    assert {a.question_text for a in await rig.answers()} == {"How did you build the ledger?"}


async def test_redo_after_reconnect_uses_the_stored_question(rig: Rig) -> None:
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    first = uuid.UUID(rig.emitted.of("answer_started")[0]["answer"]["id"])
    await rig.copilot.on_stop(ended=False)

    second = Rig(rig.factory, rig.meeting_id, FakeLLM())
    await second.copilot.on_start(rig.meeting_id, [AudioSource.TAB])
    await second.copilot.on_control(
        AnswerRedoMessage(type="answer_redo", answer_id=first, length="longer")
    )
    await wait_for(lambda: bool(second.emitted.of("answer_completed")))
    assert "length: standard (" in second.llm.stream_calls[-1]
    assert "<question>How did you build the ledger?</question>" in second.llm.stream_calls[-1]


async def test_redo_of_an_unknown_answer_does_nothing(rig: Rig) -> None:
    await rig.copilot.on_control(
        AnswerRedoMessage(type="answer_redo", answer_id=uuid.uuid4(), length="longer")
    )
    await asyncio.sleep(0.1)
    assert rig.emitted.events == []


PREPARED_TEXT = "We used double-entry bookkeeping.\n- every movement is two rows"


async def prepared_rig(
    engine: AsyncEngine, *, answer_style: str | None = "script", edited: bool = False
) -> tuple[Rig, uuid.UUID]:
    embedder = HashingEmbeddingProvider(256)
    rig = await make_rig(engine, FakeLLM(), embedder=embedder)
    question = "How does the ledger keep balances correct?"
    async with rig.factory() as db:
        meeting = await db.get(Meeting, rig.meeting_id)
        assert meeting is not None
        prepared = PreparedAnswer(
            project_id=meeting.project_id,
            question=question,
            answer_text=PREPARED_TEXT,
            missing_information=["Exact transaction volume"],
            status=PreparedStatus.READY,
            origin=PreparedOrigin.MANUAL,
            embedding=await embedder.embed_query(question),
            embedding_model=embedder.model_id,
            answer_style=answer_style,
            edited=edited,
        )
        db.add(prepared)
        await db.commit()
    return rig, prepared.id


async def test_a_prepared_question_is_answered_instantly(
    engine: AsyncEngine, clean_db: None
) -> None:
    rig, prepared_id = await prepared_rig(engine)
    await rig.say("How does the ledger keep balances correct?", speech_ended_at=time.monotonic())
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))

    assert rig.emitted.of("answer_started") == []  # nothing to stream
    assert rig.llm.stream_calls == []  # no generation at all
    completed = rig.emitted.of("answer_completed")[0]["answer"]
    assert completed["prepared_answer_id"] == str(prepared_id)
    assert completed["answer_text"] == PREPARED_TEXT
    assert completed["missing_information"] == ["Exact transaction volume"]
    [answer] = await rig.answers()
    assert answer.status is AnswerStatus.COMPLETED and answer.llm_model == "prepared"
    assert answer.speech_to_first_token_ms is not None


async def test_an_unprepared_question_is_generated(engine: AsyncEngine, clean_db: None) -> None:
    rig, _ = await prepared_rig(engine)
    await rig.say("What was the hardest bug you fixed?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    [answer] = await rig.answers()
    assert answer.prepared_answer_id is None
    assert len(rig.llm.stream_calls) == 1


async def test_redo_of_a_prepared_answer_generates_a_fresh_one(
    engine: AsyncEngine, clean_db: None
) -> None:
    rig, _ = await prepared_rig(engine)
    await rig.say("How does the ledger keep balances correct?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    first = uuid.UUID(rig.emitted.of("answer_completed")[0]["answer"]["id"])
    await rig.copilot.on_control(
        AnswerRedoMessage(type="answer_redo", answer_id=first, length="longer")
    )
    await wait_for(lambda: len(rig.emitted.of("answer_completed")) == 2)
    second = rig.emitted.of("answer_completed")[1]["answer"]
    assert second["prepared_answer_id"] is None
    assert len(rig.llm.stream_calls) == 1


def ask(text: str) -> AskMessage:
    return AskMessage(type="ask", text=text)


async def test_a_typed_lookup_is_answered_tersely(rig: Rig) -> None:
    await rig.copilot.on_control(ask("When was the ledger built?"))
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    started = rig.emitted.of("answer_started")[0]["answer"]
    assert (started["origin"], started["question_text"]) == ("typed", "When was the ledger built?")
    assert rig.llm.stream_systems == [LOOKUP_SYSTEM]
    assert rig.llm.json_calls == []  # no question detection for typed lookups
    [answer] = await rig.answers()
    assert answer.origin == AnswerOrigin.TYPED and answer.status is AnswerStatus.COMPLETED


async def test_a_lookup_does_not_interrupt_the_spoken_answer(rig: Rig) -> None:
    rig.llm._delay = 0.05
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_delta")))
    await rig.copilot.on_control(ask("When was it built?"))
    await wait_for(lambda: len(rig.emitted.of("answer_completed")) == 2, wait_s=10)
    assert rig.emitted.of("answer_cancelled") == []
    assert {a.origin for a in await rig.answers()} == {AnswerOrigin.DETECTED, AnswerOrigin.TYPED}


async def test_a_lookup_is_not_a_duplicate_or_follow_up_anchor(rig: Rig) -> None:
    await rig.copilot.on_control(ask("How did you build the ledger?"))
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: len(rig.emitted.of("answer_completed")) == 2)
    assert rig.emitted.of("question_duplicate") == []
    lookup, spoken = await rig.answers()
    assert lookup.origin == AnswerOrigin.TYPED and spoken.parent_answer_id is None


async def test_a_lookup_can_be_stopped_but_not_redone(rig: Rig) -> None:
    rig.llm._delay = 0.05
    await rig.copilot.on_control(ask("When was the ledger built?"))
    await wait_for(lambda: bool(rig.emitted.of("answer_delta")))
    answer_id = uuid.UUID(rig.emitted.of("answer_started")[0]["answer"]["id"])
    await rig.copilot.on_control(AnswerCancelMessage(type="answer_cancel", answer_id=answer_id))
    await wait_for(lambda: bool(rig.emitted.of("answer_cancelled")))

    await rig.copilot.on_control(
        AnswerRedoMessage(type="answer_redo", answer_id=answer_id, length="longer")
    )
    await asyncio.sleep(0.1)
    assert len(rig.emitted.of("answer_started")) == 1


async def test_technical_questions_get_an_outline(rig: Rig) -> None:
    await rig.say("How would you scale the ledger to ten times the traffic?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    assert "<format>technical or system-design question." in rig.llm.stream_calls[-1]

    # A redo keeps the outline.
    answer_id = uuid.UUID(rig.emitted.of("answer_started")[0]["answer"]["id"])
    await rig.copilot.on_control(
        AnswerRedoMessage(type="answer_redo", answer_id=answer_id, length="shorter")
    )
    await wait_for(lambda: len(rig.emitted.of("answer_completed")) == 2)
    assert "<format>technical or system-design question." in rig.llm.stream_calls[-1]


async def test_behavioral_questions_get_a_star_outline(rig: Rig) -> None:
    await rig.say("Tell me about a time you disagreed with your team on the ledger.")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    assert '"- Situation: …"' in rig.llm.stream_calls[-1]


async def test_project_questions_stay_free_form(rig: Rig) -> None:
    await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    assert "<format>" not in rig.llm.stream_calls[-1]


async def test_answer_now_keeps_the_detected_outline(rig: Rig) -> None:
    rig.copilot._turn_gap_s = 30
    await rig.say("So how would you scale it")  # no "?" and trailing off: waits out the pause
    await rig.copilot.on_control(ANSWER_NOW)
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    assert "<format>technical" in rig.llm.stream_calls[-1]


async def test_nothing_is_answered_after_the_copilot_stops(rig: Rig) -> None:
    # Ending the meeting stops the copilot first; transcription then drains what was said.
    await rig.copilot.on_stop(ended=True)
    await rig.say("How did you build the ledger?")
    await asyncio.sleep(0.2)
    assert rig.llm.json_calls == []
    assert await rig.answers() == []


async def test_an_unanswered_turn_is_handed_to_the_next_connection(
    engine: AsyncEngine, clean_db: None
) -> None:
    rig = await make_rig(engine, FakeLLM())
    rig.copilot._turn_gap_s = 30  # still waiting out the pause when the connection drops
    trigger = await rig.say("So the ledger design")
    assert rig.copilot.take_unfinished() == [trigger]
    await rig.copilot.on_stop(ended=False)
    assert await rig.answers() == []

    # The next connection loaded it as history, then gets it handed over: answered once,
    # and not repeated in the history the prompt sees.
    second = Rig(rig.factory, rig.meeting_id, FakeLLM())
    await second.copilot.on_start(rig.meeting_id, [AudioSource.TAB])
    await second.copilot.on_final(trigger)
    await second.copilot.on_final(trigger)  # delivered twice: still one turn
    await second.copilot.on_control(ANSWER_NOW)
    await wait_for(lambda: bool(second.emitted.of("answer_completed")))
    [answer] = await second.answers()
    assert answer.question_text == "So the ledger design"
    assert answer.trigger_segment_id == trigger.id
    assert second.llm.json_calls[0].count("So the ledger design") == 1


async def test_a_turn_still_being_detected_is_handed_over(
    engine: AsyncEngine, clean_db: None
) -> None:
    class SlowDetection(FakeLLM):
        async def generate_json(self, *, system: str, prompt: str, schema: type[T]) -> T:
            await asyncio.sleep(0.3)
            return await super().generate_json(system=system, prompt=prompt, schema=schema)

    rig = await make_rig(engine, SlowDetection())
    trigger = await rig.say("How did you build the ledger?")
    await wait_for(lambda: bool(rig.emitted.of("copilot_state")))
    assert rig.copilot.take_unfinished() == [trigger]
    await rig.copilot.on_stop(ended=False)
    assert await rig.answers() == []


async def test_answer_now_is_kept_while_an_earlier_turn_is_still_being_handled(
    engine: AsyncEngine, clean_db: None
) -> None:
    rig = await make_rig(engine, FakeLLM())
    rig.copilot._turn_gap_s = 0.05
    async with rig.copilot._turn_lock:  # an earlier turn is still in detection
        await rig.say("Your ledger architecture sounds interesting")  # a statement
        await asyncio.sleep(0.1)  # its pause is over: that task now waits for the lock too
        await rig.copilot.on_control(ANSWER_NOW)
        await asyncio.sleep(0.05)
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    [answer] = await rig.answers()
    assert answer.question_text == "Your ledger architecture sounds interesting"


async def test_a_prepared_answer_in_the_other_style_is_not_served(
    engine: AsyncEngine, clean_db: None
) -> None:
    rig, _ = await prepared_rig(engine, answer_style="points")  # the user reads aloud (script)
    await rig.say("How does the ledger keep balances correct?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    [answer] = await rig.answers()
    assert answer.prepared_answer_id is None and answer.answer_text != PREPARED_TEXT


async def test_a_prepared_answer_the_user_wrote_is_served_in_any_style(
    engine: AsyncEngine, clean_db: None
) -> None:
    rig, prepared_id = await prepared_rig(engine, answer_style=None, edited=True)
    await rig.say("How does the ledger keep balances correct?")
    await wait_for(lambda: bool(rig.emitted.of("answer_completed")))
    [answer] = await rig.answers()
    assert answer.prepared_answer_id == prepared_id

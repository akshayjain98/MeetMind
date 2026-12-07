"""Background interview prep: suggest likely questions, then answer and embed each one.

Jobs run one at a time per worker (like ingestion), but a project's answers are written a few at a
time. Every row records its own outcome (ready/failed), so the UI just polls the list.
"""

import asyncio
import contextlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import undefer

from app.copilot.answerer import AnswerGenerator
from app.copilot.context import CopilotContext, build_context
from app.copilot.prompts import QUESTIONS_SYSTEM, QuestionSuggestions, questions_prompt
from app.copilot.text import question_hash, similarity
from app.core.logging import get_logger
from app.models import PreparedAnswer, PreparedOrigin, PreparedStatus, Project, UserProfile
from app.providers.embeddings import EmbeddingError, EmbeddingProvider
from app.providers.llm import LLMError, LLMProvider
from app.schemas.settings import DEFAULT_ANSWER_STYLE

logger = get_logger(__name__)

MAX_PER_PROJECT = 100
QUESTION_MAX_CHARS = 500
# Suggested questions this close to one already listed are dropped as repeats.
REPEAT_SIMILARITY = 0.8

JobKind = Literal["suggest", "process", "recover"]
Job = tuple[JobKind, uuid.UUID | None, int]


async def load_context(db: AsyncSession, project_id: uuid.UUID) -> CopilotContext | None:
    row = (
        await db.execute(
            select(Project, UserProfile)
            .join(UserProfile, UserProfile.id == Project.profile_id)
            .where(Project.id == project_id)
        )
    ).first()
    return build_context(row[1], row[0]) if row else None


def _wrong_style(style: Any) -> Any:
    """A generated answer written in another style than ``style`` (or in an unknown one)."""
    return and_(
        PreparedAnswer.edited.is_(False),
        PreparedAnswer.answer_text != "",
        PreparedAnswer.answer_style.is_distinct_from(style),
    )


def is_repeat(question: str, existing: list[str]) -> bool:
    digest = question_hash(question)
    return any(
        question_hash(q) == digest or similarity(q, question) >= REPEAT_SIMILARITY for q in existing
    )


class PrepWorker:
    PARALLEL_ANSWERS = 3

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        llm: LLMProvider,
        embedder: EmbeddingProvider,
        generator: AnswerGenerator,
    ) -> None:
        self._session_factory = session_factory
        self._llm = llm
        self._embedder = embedder
        self._generator = generator
        self._queue: asyncio.Queue[Job] = asyncio.Queue()
        self._queued: set[Job] = set()
        self._suggesting: set[uuid.UUID] = set()
        self._errors: dict[uuid.UUID, str] = {}
        self._task: asyncio.Task[None] | None = None

    # --- API for the service ---

    def suggest(self, project_id: uuid.UUID, count: int) -> None:
        self._suggesting.add(project_id)
        self._errors.pop(project_id, None)
        self._put(("suggest", project_id, count))

    def process(self, project_id: uuid.UUID) -> None:
        self._put(("process", project_id, 0))

    def is_suggesting(self, project_id: uuid.UUID) -> bool:
        return project_id in self._suggesting

    def suggest_error(self, project_id: uuid.UUID) -> str | None:
        return self._errors.get(project_id)

    def enqueue_recovery(self) -> None:
        self._put(("recover", None, 0))

    # --- lifecycle ---

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="prep-worker")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def drain(self) -> None:
        await self._queue.join()

    def _put(self, job: Job) -> None:
        if job not in self._queued:
            self._queued.add(job)
            self._queue.put_nowait(job)

    async def _run(self) -> None:
        while True:
            job = await self._queue.get()
            self._queued.discard(job)
            kind, project_id, count = job
            try:
                if kind == "recover":
                    await self._recover()
                elif kind == "suggest" and project_id is not None:
                    await self._suggest(project_id, count)
                elif kind == "process" and project_id is not None:
                    await self._process(project_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("prep_job_failed", kind=kind, project_id=str(project_id))
            finally:
                if kind == "suggest" and project_id is not None:
                    self._suggesting.discard(project_id)
                self._queue.task_done()

    # --- jobs ---

    async def _recover(self) -> None:
        """After a restart: finish pending rows; re-embed questions from another embedding model;
        rewrite generated answers that aren't in their owner's answer style."""
        user_style = func.coalesce(
            UserProfile.copilot_settings["answer_style"].astext, DEFAULT_ANSWER_STYLE
        )
        async with self._session_factory() as db:
            project_ids = await db.scalars(
                select(PreparedAnswer.project_id)
                .join(Project, Project.id == PreparedAnswer.project_id)
                .join(UserProfile, UserProfile.id == Project.profile_id)
                .where(
                    or_(
                        PreparedAnswer.status == PreparedStatus.PENDING,
                        PreparedAnswer.embedding_model.is_distinct_from(self._embedder.model_id),
                        _wrong_style(user_style),
                    )
                )
                .distinct()
            )
            for project_id in project_ids:
                self.process(project_id)

    async def _suggest(self, project_id: uuid.UUID, count: int) -> None:
        async with self._session_factory() as db:
            context = await load_context(db, project_id)
            if context is None:
                return
            existing = list(
                await db.scalars(
                    select(PreparedAnswer.question).where(PreparedAnswer.project_id == project_id)
                )
            )
            room = MAX_PER_PROJECT - len(existing)
            if room <= 0:
                self._errors[project_id] = (
                    f"This project already has {MAX_PER_PROJECT} prepared answers."
                )
                return
            count = min(count, room)
            try:
                suggestions = await self._llm.generate_json(
                    system=QUESTIONS_SYSTEM,
                    prompt=questions_prompt(context, existing, count),
                    schema=QuestionSuggestions,
                )
            except LLMError as exc:
                self._errors[project_id] = str(exc)
                return
            added = 0
            # Rows from one transaction would share now(): spread them out so the list keeps
            # the model's order (most likely first).
            started = datetime.now(UTC)
            for raw in suggestions.questions:
                question = " ".join(raw.split())[:QUESTION_MAX_CHARS]
                if added >= count or not question or is_repeat(question, existing):
                    continue
                db.add(
                    PreparedAnswer(
                        project_id=project_id,
                        question=question,
                        origin=PreparedOrigin.SUGGESTED,
                        created_at=started + timedelta(milliseconds=added),
                    )
                )
                existing.append(question)
                added += 1
            await db.commit()
        logger.info("prep_questions_suggested", project_id=str(project_id), added=added)
        await self._process(project_id)

    async def _process(self, project_id: uuid.UUID) -> None:
        async with self._session_factory() as db:
            context = await load_context(db, project_id)
            if context is None:
                return
            ids = list(
                await db.scalars(
                    select(PreparedAnswer.id)
                    .where(
                        PreparedAnswer.project_id == project_id,
                        or_(
                            PreparedAnswer.status == PreparedStatus.PENDING,
                            PreparedAnswer.embedding_model.is_distinct_from(
                                self._embedder.model_id
                            ),
                            _wrong_style(context.answer_style),
                        ),
                    )
                    .order_by(PreparedAnswer.created_at)
                )
            )
        limit = asyncio.Semaphore(self.PARALLEL_ANSWERS)

        async def one(prepared_id: uuid.UUID) -> None:
            async with limit:
                await self._prepare(context, prepared_id)

        await asyncio.gather(*(one(i) for i in ids))

    async def _prepare(self, context: CopilotContext, prepared_id: uuid.UUID) -> None:
        async with self._session_factory() as db:
            row = await db.get(
                PreparedAnswer, prepared_id, options=[undefer(PreparedAnswer.embedding)]
            )
            if row is None:
                return
            question = row.question
            needs_answer = not row.edited and (
                not row.answer_text or row.answer_style != context.answer_style
            )
            needs_embedding = (
                row.embedding is None or row.embedding_model != self._embedder.model_id
            )

        answer = None
        embedding = None
        error = None
        try:
            if needs_answer:

                async def ignore(_: str) -> None:
                    return None

                answer = await self._generator.generate(context, [], question, ignore)
                if not answer.text:
                    raise LLMError("The model returned an empty answer.")
            if needs_embedding:
                embedding = await self._embedder.embed_query(question)
        except (LLMError, EmbeddingError) as exc:
            error = str(exc)
        except Exception:
            logger.exception("prep_answer_failed", prepared_id=str(prepared_id))
            error = "Couldn't prepare this answer."

        async with self._session_factory() as db:
            row = await db.get(PreparedAnswer, prepared_id)
            if row is None or row.question != question:
                return  # deleted, or edited meanwhile (that edit queued its own run)
            if error is not None:
                row.status = PreparedStatus.FAILED
                row.error_message = error
            else:
                if answer is not None and not row.edited:
                    row.answer_style = context.answer_style
                    row.answer_text = answer.text
                    row.missing_information = answer.missing_information
                    row.evidence = answer.evidence
                if embedding is not None:
                    row.embedding = embedding
                    row.embedding_model = self._embedder.model_id
                row.status = PreparedStatus.READY
                row.error_message = None
            await db.commit()

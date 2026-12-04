import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError
from app.models import PreparedAnswer, PreparedOrigin, PreparedStatus, Project
from app.prep.worker import MAX_PER_PROJECT, PrepWorker, is_repeat
from app.schemas.prepared import PreparedAnswerRead, PreparedUpdate, PrepState


class PrepService:
    def __init__(self, session: AsyncSession, worker: PrepWorker) -> None:
        self._session = session
        self._worker = worker

    async def state(self, project: Project) -> PrepState:
        rows = await self._session.scalars(
            select(PreparedAnswer)
            .where(PreparedAnswer.project_id == project.id)
            .order_by(PreparedAnswer.created_at, PreparedAnswer.id)
        )
        return PrepState(
            suggesting=self._worker.is_suggesting(project.id),
            suggest_error=self._worker.suggest_error(project.id),
            items=[PreparedAnswerRead.model_validate(r) for r in rows],
        )

    async def suggest(self, project: Project, count: int) -> PrepState:
        self._worker.suggest(project.id, count)
        return await self.state(project)

    async def get(self, project: Project, prepared_id: uuid.UUID) -> PreparedAnswer:
        row = await self._session.get(PreparedAnswer, prepared_id)
        if row is None or row.project_id != project.id:
            raise NotFoundError("Prepared answer not found.")
        return row

    async def create(self, project: Project, question: str) -> PreparedAnswer:
        existing = list(
            await self._session.scalars(
                select(PreparedAnswer.question).where(PreparedAnswer.project_id == project.id)
            )
        )
        if len(existing) >= MAX_PER_PROJECT:
            raise ConflictError(f"A project can have at most {MAX_PER_PROJECT} prepared answers.")
        if is_repeat(question, existing):
            raise ConflictError("That question is already in the list.")
        row = PreparedAnswer(project_id=project.id, question=question, origin=PreparedOrigin.MANUAL)
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        self._worker.process(project.id)
        return row

    async def update(
        self, project: Project, row: PreparedAnswer, body: PreparedUpdate
    ) -> PreparedAnswer:
        pending = False
        if body.question != row.question:
            row.question = body.question
            row.embedding = None
            row.embedding_model = None
            pending = True
        if body.answer_text != row.answer_text:
            row.answer_text = body.answer_text
            row.edited = bool(body.answer_text)
            # The user's own words: what the model flagged as missing no longer applies.
            row.missing_information = []
            if not body.answer_text:
                row.evidence = []
                pending = True
        if pending:
            row.status = PreparedStatus.PENDING
            row.error_message = None
        await self._session.commit()
        await self._session.refresh(row)
        if pending:
            self._worker.process(project.id)
        return row

    async def regenerate(self, project: Project, row: PreparedAnswer) -> PreparedAnswer:
        row.answer_text = ""
        row.edited = False
        row.missing_information = []
        row.evidence = []
        row.status = PreparedStatus.PENDING
        row.error_message = None
        await self._session.commit()
        await self._session.refresh(row)
        self._worker.process(project.id)
        return row

    async def delete(self, row: PreparedAnswer) -> None:
        await self._session.delete(row)
        await self._session.commit()

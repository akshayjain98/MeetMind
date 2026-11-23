import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AIAnswer, Meeting, Project, TranscriptSegment


class MeetingRepository:
    """Meetings are owned through their project; lookups always join to check the owner."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_owned(self, meeting_id: uuid.UUID, owner_id: uuid.UUID) -> Meeting | None:
        return await self._session.scalar(
            select(Meeting)
            .join(Project, Project.id == Meeting.project_id)
            .where(Meeting.id == meeting_id, Project.profile_id == owner_id)
        )

    async def list_for_project(self, project_id: uuid.UUID) -> list[Meeting]:
        result = await self._session.scalars(
            select(Meeting)
            .where(Meeting.project_id == project_id)
            .order_by(Meeting.created_at.desc())
        )
        return list(result)

    def add(self, meeting: Meeting) -> None:
        self._session.add(meeting)


async def transcript_for_meeting(
    session: AsyncSession, meeting_id: uuid.UUID
) -> list[TranscriptSegment]:
    result = await session.scalars(
        select(TranscriptSegment)
        .where(TranscriptSegment.meeting_id == meeting_id)
        .order_by(TranscriptSegment.start_ms, TranscriptSegment.sequence)
    )
    return list(result)


async def answers_for_meeting(session: AsyncSession, meeting_id: uuid.UUID) -> list[AIAnswer]:
    result = await session.scalars(
        select(AIAnswer).where(AIAnswer.meeting_id == meeting_id).order_by(AIAnswer.created_at)
    )
    return list(result)


async def meeting_summaries(session: AsyncSession, owner_id: uuid.UUID) -> list[dict[str, Any]]:
    answers = (
        select(func.count(AIAnswer.id))
        .where(AIAnswer.meeting_id == Meeting.id)
        .correlate(Meeting)
        .scalar_subquery()
    )
    segments = (
        select(func.count(TranscriptSegment.id))
        .where(TranscriptSegment.meeting_id == Meeting.id)
        .correlate(Meeting)
        .scalar_subquery()
    )
    rows = await session.execute(
        select(Meeting, Project.name, answers, segments)
        .join(Project, Project.id == Meeting.project_id)
        .where(Project.profile_id == owner_id)
        .order_by(Meeting.created_at.desc())
    )
    return [
        {
            "id": meeting.id,
            "title": meeting.title,
            "status": meeting.status,
            "project_id": meeting.project_id,
            "project_name": project_name,
            "started_at": meeting.started_at,
            "ended_at": meeting.ended_at,
            "created_at": meeting.created_at,
            "answer_count": answer_count,
            "segment_count": segment_count,
        }
        for meeting, project_name, answer_count, segment_count in rows.all()
    ]

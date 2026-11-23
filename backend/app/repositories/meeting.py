import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Meeting, Project, TranscriptSegment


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

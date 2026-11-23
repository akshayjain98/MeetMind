import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, NotFoundError
from app.core.logging import get_logger
from app.models import (
    AIAnswer,
    AudioSource,
    Meeting,
    MeetingStatus,
    Project,
    TranscriptSegment,
)
from app.realtime.registry import SessionRegistry
from app.repositories.meeting import (
    MeetingRepository,
    answers_for_meeting,
    meeting_summaries,
    transcript_for_meeting,
)

logger = get_logger(__name__)


class MeetingEndedError(AppError):
    status_code = 409
    code = "meeting_ended"


class MeetingService:
    def __init__(
        self, session: AsyncSession, meetings: MeetingRepository, registry: SessionRegistry
    ) -> None:
        self._session = session
        self._meetings = meetings
        self._registry = registry

    async def create(self, project: Project, title: str | None) -> Meeting:
        meeting = Meeting(project_id=project.id, title=title or None)
        self._meetings.add(meeting)
        await self._session.commit()
        await self._session.refresh(meeting)
        logger.info("meeting_created", meeting_id=str(meeting.id), project_id=str(project.id))
        return meeting

    async def list_for_project(self, project: Project) -> list[Meeting]:
        return await self._meetings.list_for_project(project.id)

    async def get_owned(self, meeting_id: uuid.UUID, owner_id: uuid.UUID) -> Meeting:
        meeting = await self._meetings.get_owned(meeting_id, owner_id)
        if meeting is None:
            raise NotFoundError("Meeting not found.")
        return meeting

    async def start(self, meeting: Meeting, sources: list[AudioSource]) -> Meeting:
        """Called when a live connection begins. Idempotent across reconnects."""
        if meeting.status == MeetingStatus.ENDED:
            raise MeetingEndedError("This meeting has ended.")
        if meeting.status != MeetingStatus.LIVE:
            meeting.status = MeetingStatus.LIVE
            meeting.started_at = meeting.started_at or datetime.now(UTC)
        meeting.settings = {
            **meeting.settings,
            "sources": [s.value for s in sources],
            "sample_rate": 16_000,
        }
        await self._session.commit()
        await self._session.refresh(meeting)
        return meeting

    async def end(self, meeting: Meeting) -> Meeting:
        if meeting.status != MeetingStatus.ENDED:
            now = datetime.now(UTC)
            meeting.status = MeetingStatus.ENDED
            meeting.started_at = meeting.started_at or now  # ended-without-starting is allowed
            meeting.ended_at = now
            await self._session.commit()
            await self._session.refresh(meeting)
            logger.info("meeting_ended", meeting_id=str(meeting.id))
        await self._registry.end(meeting.id)
        return meeting

    async def transcript(self, meeting: Meeting) -> list[TranscriptSegment]:
        return await transcript_for_meeting(self._session, meeting.id)

    async def answers(self, meeting: Meeting) -> list[AIAnswer]:
        return await answers_for_meeting(self._session, meeting.id)

    async def summaries(self, owner_id: uuid.UUID) -> list[dict[str, Any]]:
        return await meeting_summaries(self._session, owner_id)

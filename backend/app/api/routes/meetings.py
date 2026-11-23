import uuid
from typing import Any

from fastapi import APIRouter, WebSocket, status

from app.api.deps import CurrentProfile, MeetingServiceDep, OwnedProject, WebSocketProfileId
from app.models import AIAnswer, Meeting, TranscriptSegment
from app.realtime.session import MeetingSession
from app.schemas.answer import AnswerRead, MeetingSummary
from app.schemas.common import ERROR_RESPONSES, ErrorResponse
from app.schemas.meeting import MeetingCreate, MeetingRead, TranscriptSegmentRead

router = APIRouter(tags=["meetings"], responses=ERROR_RESPONSES)

_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Not found"}
}


@router.post(
    "/projects/{project_id}/meetings",
    response_model=MeetingRead,
    status_code=status.HTTP_201_CREATED,
    responses=_NOT_FOUND,
)
async def create_meeting(
    body: MeetingCreate, project: OwnedProject, service: MeetingServiceDep
) -> Meeting:
    return await service.create(project, body.title)


@router.get(
    "/projects/{project_id}/meetings", response_model=list[MeetingRead], responses=_NOT_FOUND
)
async def list_meetings(project: OwnedProject, service: MeetingServiceDep) -> list[Meeting]:
    return await service.list_for_project(project)


@router.get("/meetings", response_model=list[MeetingSummary])
async def list_all_meetings(
    profile: CurrentProfile, service: MeetingServiceDep
) -> list[dict[str, Any]]:
    """Every meeting across your projects, newest first, with answer/segment counts."""
    return await service.summaries(profile.id)


@router.get("/meetings/{meeting_id}", response_model=MeetingRead, responses=_NOT_FOUND)
async def get_meeting(
    meeting_id: uuid.UUID, profile: CurrentProfile, service: MeetingServiceDep
) -> Meeting:
    return await service.get_owned(meeting_id, profile.id)


@router.post("/meetings/{meeting_id}/end", response_model=MeetingRead, responses=_NOT_FOUND)
async def end_meeting(
    meeting_id: uuid.UUID, profile: CurrentProfile, service: MeetingServiceDep
) -> Meeting:
    """End a meeting. Any live connection for it is told and closed."""
    return await service.end(await service.get_owned(meeting_id, profile.id))


@router.get(
    "/meetings/{meeting_id}/transcript",
    response_model=list[TranscriptSegmentRead],
    responses=_NOT_FOUND,
)
async def get_transcript(
    meeting_id: uuid.UUID, profile: CurrentProfile, service: MeetingServiceDep
) -> list[TranscriptSegment]:
    """Final transcript segments, in time order (both sources interleaved)."""
    return await service.transcript(await service.get_owned(meeting_id, profile.id))


@router.get("/meetings/{meeting_id}/answers", response_model=list[AnswerRead], responses=_NOT_FOUND)
async def get_answers(
    meeting_id: uuid.UUID, profile: CurrentProfile, service: MeetingServiceDep
) -> list[AIAnswer]:
    """Questions detected in the meeting and the answers suggested for them, oldest first."""
    return await service.answers(await service.get_owned(meeting_id, profile.id))


@router.websocket("/ws/meetings/{meeting_id}")
async def meeting_socket(
    websocket: WebSocket, meeting_id: uuid.UUID, profile_id: WebSocketProfileId
) -> None:
    """Live audio for one meeting. Protocol: see app/realtime/protocol.py."""
    state = websocket.app.state
    await MeetingSession(
        websocket,
        meeting_id=meeting_id,
        profile_id=profile_id,
        session_factory=state.session_factory,
        registry=state.session_registry,
        consumer_factory=state.audio_consumer_factory,
    ).run()

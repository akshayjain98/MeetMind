"""Import every model so ``Base.metadata`` is complete (Alembic autogenerate relies on this)."""

from app.models.answer import AIAnswer
from app.models.document import ProjectDocument
from app.models.enums import (
    AnswerOrigin,
    AnswerStatus,
    AudioSource,
    DocumentStatus,
    KnowledgeSourceType,
    MeetingStatus,
    PreparedOrigin,
    PreparedStatus,
    SpeakerRole,
)
from app.models.knowledge import ProjectKnowledge
from app.models.meeting import Meeting
from app.models.prepared import PreparedAnswer
from app.models.profile import UserProfile
from app.models.project import Project
from app.models.transcript import TranscriptSegment

__all__ = [
    "AIAnswer",
    "AnswerOrigin",
    "AnswerStatus",
    "AudioSource",
    "DocumentStatus",
    "KnowledgeSourceType",
    "Meeting",
    "MeetingStatus",
    "PreparedAnswer",
    "PreparedOrigin",
    "PreparedStatus",
    "Project",
    "ProjectDocument",
    "ProjectKnowledge",
    "SpeakerRole",
    "TranscriptSegment",
    "UserProfile",
]

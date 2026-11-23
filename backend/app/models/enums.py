from enum import StrEnum


class DocumentStatus(StrEnum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class KnowledgeSourceType(StrEnum):
    DOCUMENT = "document"  # chunk of an uploaded document
    PROJECT_FIELD = "project_field"  # chunk derived from a structured project field


class MeetingStatus(StrEnum):
    CREATED = "created"
    LIVE = "live"
    ENDED = "ended"
    FAILED = "failed"


class AudioSource(StrEnum):
    MICROPHONE = "microphone"
    TAB = "tab"


class SpeakerRole(StrEnum):
    USER = "user"
    INTERVIEWER = "interviewer"
    UNKNOWN = "unknown"


class AnswerStatus(StrEnum):
    STREAMING = "streaming"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"

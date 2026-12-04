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


class PreparedStatus(StrEnum):
    PENDING = "pending"  # waiting for its answer and/or question embedding
    READY = "ready"
    FAILED = "failed"


class PreparedOrigin(StrEnum):
    SUGGESTED = "suggested"  # a likely question the model suggested
    MANUAL = "manual"  # a question the user added


class AnswerOrigin(StrEnum):
    DETECTED = "detected"  # the interviewer asked (or the user asked to answer their turn)
    TYPED = "typed"  # the user typed a quick lookup during the meeting

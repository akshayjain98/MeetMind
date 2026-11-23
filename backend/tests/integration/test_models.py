"""Schema behaviour verified against real PostgreSQL: defaults, constraints, cascades."""

import hashlib
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AIAnswer,
    AnswerStatus,
    AudioSource,
    DocumentStatus,
    KnowledgeSourceType,
    Meeting,
    MeetingStatus,
    Project,
    ProjectDocument,
    ProjectKnowledge,
    SpeakerRole,
    TranscriptSegment,
    UserProfile,
)

pytestmark = pytest.mark.integration


def sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def make_profile(**overrides: Any) -> UserProfile:
    values: dict[str, Any] = {
        "username": f"user-{uuid.uuid4().hex[:12]}",
        "password_hash": "not-a-real-hash",
        "full_name": "Test User",
    }
    values.update(overrides)
    return UserProfile(**values)


async def make_project(session: AsyncSession, name: str = "Payments Platform") -> Project:
    profile = make_profile()
    project = Project(profile=profile, name=name, technologies=["FastAPI", "PostgreSQL"])
    session.add(project)
    await session.flush()
    return project


def make_document(project: Project, content_sha: str, path: str) -> ProjectDocument:
    return ProjectDocument(
        project=project,
        original_filename="design.pdf",
        stored_path=path,
        content_type="application/pdf",
        size_bytes=1024,
        sha256=content_sha,
    )


def make_segment(meeting: Meeting, sequence: int, **overrides: Any) -> TranscriptSegment:
    values: dict[str, Any] = {
        "meeting": meeting,
        "source": AudioSource.TAB,
        "speaker_role": SpeakerRole.INTERVIEWER,
        "sequence": sequence,
        "start_ms": sequence * 1000,
        "end_ms": sequence * 1000 + 800,
        "text": "How did you design the retry logic?",
    }
    values.update(overrides)
    return TranscriptSegment(**values)


async def expect_integrity_error(session: AsyncSession, build: Callable[[], object]) -> None:
    session.add(build())
    with pytest.raises(IntegrityError):
        await session.flush()
    await session.rollback()


async def test_full_object_graph_with_server_defaults(session: AsyncSession) -> None:
    project = await make_project(session)
    meeting = Meeting(project=project, title="Interview")
    segment = make_segment(meeting, 1)
    answer = AIAnswer(
        meeting=meeting,
        trigger_segment=segment,
        question_text=segment.text,
        question_hash=sha(segment.text),
    )
    session.add(answer)
    await session.flush()
    session.expunge_all()

    loaded = await session.scalar(select(AIAnswer).where(AIAnswer.id == answer.id))
    assert loaded is not None
    assert isinstance(loaded.id, uuid.UUID)
    assert loaded.status is AnswerStatus.STREAMING
    assert loaded.answer_text == ""
    assert loaded.missing_information == []
    assert loaded.evidence == []
    assert loaded.created_at.tzinfo is not None

    loaded_meeting = await session.get(Meeting, meeting.id)
    assert loaded_meeting is not None
    assert loaded_meeting.status is MeetingStatus.CREATED
    assert loaded_meeting.settings == {}


async def test_jsonb_server_defaults_apply_to_raw_inserts(session: AsyncSession) -> None:
    profile_id = await session.scalar(
        text(
            "INSERT INTO user_profiles (username, password_hash, full_name) "
            "VALUES ('raw', 'x', 'Raw') RETURNING id"
        )
    )
    row = (
        await session.execute(
            text(
                "SELECT technical_skills, responsibilities, communication_style, experience "
                "FROM user_profiles WHERE id = :id"
            ),
            {"id": profile_id},
        )
    ).one()
    assert tuple(row) == ([], [], {}, [])


async def test_jsonb_round_trips_nested_structures(session: AsyncSession) -> None:
    profile = make_profile(
        technical_skills=[{"name": "Python", "level": "expert", "years": 8}],
        communication_style={"tone": "concise", "answer_length": "short"},
    )
    session.add(profile)
    await session.flush()
    session.expunge_all()
    loaded = await session.get(UserProfile, profile.id)
    assert loaded is not None
    assert loaded.technical_skills[0]["years"] == 8
    assert loaded.communication_style["tone"] == "concise"


async def test_negative_years_of_experience_rejected(session: AsyncSession) -> None:
    await expect_integrity_error(session, lambda: make_profile(years_of_experience=-1))


async def test_username_must_be_unique(session: AsyncSession) -> None:
    session.add(make_profile(username="alice"))
    await session.flush()
    await expect_integrity_error(session, lambda: make_profile(username="alice"))


async def test_username_must_be_lowercase(session: AsyncSession) -> None:
    await expect_integrity_error(session, lambda: make_profile(username="Alice"))


async def test_project_name_unique_per_profile(session: AsyncSession) -> None:
    project = await make_project(session, name="Alpha")
    await expect_integrity_error(
        session, lambda: Project(profile_id=project.profile_id, name="Alpha")
    )


async def test_same_project_name_allowed_for_different_profiles(session: AsyncSession) -> None:
    await make_project(session, name="Alpha")
    await make_project(session, name="Alpha")  # creates a second profile


async def test_duplicate_document_hash_rejected_within_project(session: AsyncSession) -> None:
    project = await make_project(session)
    session.add(make_document(project, sha("a"), "uploads/1"))
    await session.flush()
    await expect_integrity_error(session, lambda: make_document(project, sha("a"), "uploads/2"))


async def test_same_document_hash_allowed_across_projects(session: AsyncSession) -> None:
    p1 = await make_project(session, name="One")
    p2 = await make_project(session, name="Two")
    session.add_all([make_document(p1, sha("a"), "u/1"), make_document(p2, sha("a"), "u/2")])
    await session.flush()


async def test_document_defaults(session: AsyncSession) -> None:
    project = await make_project(session)
    doc = make_document(project, sha("a"), "u/1")
    session.add(doc)
    await session.flush()
    await session.refresh(doc)
    assert doc.status is DocumentStatus.UPLOADED
    assert doc.chunk_count == 0


async def test_knowledge_document_source_requires_document_id(session: AsyncSession) -> None:
    project = await make_project(session)
    await expect_integrity_error(
        session,
        lambda: ProjectKnowledge(
            project_id=project.id,
            source_type=KnowledgeSourceType.DOCUMENT,
            chunk_index=0,
            content="x",
            content_sha256=sha("x"),
        ),
    )


async def test_knowledge_field_source_forbids_document_id(session: AsyncSession) -> None:
    project = await make_project(session)
    doc = make_document(project, sha("a"), "u/1")
    session.add(doc)
    await session.flush()
    await expect_integrity_error(
        session,
        lambda: ProjectKnowledge(
            project_id=project.id,
            document_id=doc.id,
            source_type=KnowledgeSourceType.PROJECT_FIELD,
            source_ref="architecture",
            chunk_index=0,
            content="x",
            content_sha256=sha("x"),
        ),
    )


async def test_knowledge_field_chunk_unique(session: AsyncSession) -> None:
    project = await make_project(session)

    def chunk() -> ProjectKnowledge:
        return ProjectKnowledge(
            project_id=project.id,
            source_type=KnowledgeSourceType.PROJECT_FIELD,
            source_ref="architecture",
            chunk_index=0,
            content="Event-driven microservices",
            content_sha256=sha("e"),
        )

    session.add(chunk())
    await session.flush()
    await expect_integrity_error(session, chunk)


async def test_knowledge_document_chunk_unique(session: AsyncSession) -> None:
    project = await make_project(session)
    doc = make_document(project, sha("a"), "u/1")
    session.add(doc)
    await session.flush()

    def chunk() -> ProjectKnowledge:
        return ProjectKnowledge(
            project_id=project.id,
            document=doc,
            source_type=KnowledgeSourceType.DOCUMENT,
            chunk_index=3,
            content="x",
            content_sha256=sha("x"),
        )

    session.add(chunk())
    await session.flush()
    await expect_integrity_error(session, chunk)


async def test_meeting_end_before_start_rejected(session: AsyncSession) -> None:
    project = await make_project(session)
    now = datetime.now(UTC)
    await expect_integrity_error(
        session,
        lambda: Meeting(project_id=project.id, started_at=now, ended_at=now - timedelta(seconds=1)),
    )


async def test_transcript_sequence_unique_per_meeting(session: AsyncSession) -> None:
    project = await make_project(session)
    meeting = Meeting(project=project)
    session.add(make_segment(meeting, 1))
    await session.flush()
    await expect_integrity_error(session, lambda: make_segment(meeting, 1))


@pytest.mark.parametrize(
    "overrides",
    [
        {"start_ms": -1, "end_ms": 10},
        {"start_ms": 500, "end_ms": 100},
        {"confidence": 1.5},
    ],
)
async def test_transcript_segment_checks(session: AsyncSession, overrides: dict[str, Any]) -> None:
    project = await make_project(session)
    meeting = Meeting(project=project)
    session.add(meeting)
    await session.flush()
    await expect_integrity_error(session, lambda: make_segment(meeting, 1, **overrides))


async def test_invalid_enum_value_rejected_by_database(session: AsyncSession) -> None:
    project = await make_project(session)
    with pytest.raises(DBAPIError):
        await session.execute(
            text("INSERT INTO meetings (project_id, status) VALUES (:p, 'paused')"),
            {"p": project.id},
        )


async def test_deleting_segment_nulls_answer_trigger(session: AsyncSession) -> None:
    project = await make_project(session)
    meeting = Meeting(project=project)
    segment = make_segment(meeting, 1)
    answer = AIAnswer(
        meeting=meeting, trigger_segment=segment, question_text="q", question_hash=sha("q")
    )
    session.add(answer)
    await session.flush()

    await session.execute(delete(TranscriptSegment).where(TranscriptSegment.id == segment.id))
    session.expunge_all()
    reloaded = await session.get(AIAnswer, answer.id)
    assert reloaded is not None
    assert reloaded.trigger_segment_id is None


async def test_follow_up_answer_links_to_parent(session: AsyncSession) -> None:
    project = await make_project(session)
    meeting = Meeting(project=project)
    first = AIAnswer(meeting=meeting, question_text="q1", question_hash=sha("q1"))
    follow_up = AIAnswer(
        meeting=meeting, parent_answer=first, question_text="why?", question_hash=sha("why?")
    )
    session.add(follow_up)
    await session.flush()
    assert follow_up.parent_answer_id == first.id


async def test_deleting_profile_cascades_through_entire_graph(session: AsyncSession) -> None:
    """DB-level ON DELETE CASCADE: a raw DELETE must leave no orphans in any table."""
    project = await make_project(session)
    doc = make_document(project, sha("a"), "u/1")
    meeting = Meeting(project=project)
    segment = make_segment(meeting, 1)
    session.add_all(
        [
            ProjectKnowledge(
                project=project,
                document=doc,
                source_type=KnowledgeSourceType.DOCUMENT,
                chunk_index=0,
                content="x",
                content_sha256=sha("x"),
            ),
            AIAnswer(
                meeting=meeting, trigger_segment=segment, question_text="q", question_hash=sha("q")
            ),
        ]
    )
    await session.flush()

    await session.execute(delete(UserProfile).where(UserProfile.id == project.profile_id))

    for model in (
        Project,
        ProjectDocument,
        ProjectKnowledge,
        Meeting,
        TranscriptSegment,
        AIAnswer,
    ):
        count = await session.scalar(select(func.count()).select_from(model))
        assert count == 0, model.__tablename__

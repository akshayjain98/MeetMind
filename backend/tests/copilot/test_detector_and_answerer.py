import uuid
from typing import Any, TypeVar

from pydantic import BaseModel

from app.copilot.answerer import AnswerGenerator
from app.copilot.context import CopilotContext
from app.copilot.detector import QuestionDetector, should_answer
from app.copilot.prompts import Detection
from app.models import KnowledgeSourceType
from app.providers.llm import LLMError
from app.providers.llm.fake import FakeLLM
from app.rag.retriever import RetrievedChunk

T = TypeVar("T", bound=BaseModel)

CTX = CopilotContext(
    project_id=uuid.uuid4(),
    project_name="Ledger",
    profile_text="Name: Alice",
    project_text="Name: Ledger\nOverview: Card payments for merchants. Built in 2022.",
)


class FailingLLM(FakeLLM):
    async def generate_json(self, *, system: str, prompt: str, schema: type[T]) -> T:
        raise LLMError("down")


async def test_backchannels_never_reach_the_llm() -> None:
    llm = FakeLLM()
    assert await QuestionDetector(llm).detect(CTX, [], "Okay, great.") is None
    assert llm.json_calls == []


async def test_llm_detection() -> None:
    detection = await QuestionDetector(FakeLLM()).detect(CTX, [], "How did you build the ledger?")
    assert detection is not None and detection.is_question and should_answer(detection)
    assert detection.standalone_question == "How did you build the ledger?"


async def test_logistics_are_not_answered() -> None:
    detection = await QuestionDetector(FakeLLM()).detect(CTX, [], "Can you hear me okay?")
    assert detection is not None and detection.category == "logistics"
    assert not should_answer(detection)


async def test_falls_back_to_heuristics_when_the_llm_fails() -> None:
    detector = QuestionDetector(FailingLLM())
    detection = await detector.detect(CTX, [], "Why did you pick Kafka?")
    assert detection == Detection(
        is_question=True,
        category="other",
        standalone_question="Why did you pick Kafka?",
        is_follow_up=False,
    )
    assert await detector.detect(CTX, [], "We also use Kafka here at Acme.") is None


def chunk(text: str, score: float = 0.9, **kw: Any) -> RetrievedChunk:
    return RetrievedChunk(
        id=kw.get("id", uuid.uuid4()),
        content=text,
        source_type=kw.get("source_type", KnowledgeSourceType.DOCUMENT),
        source_ref=kw.get("source_ref", "Messaging"),
        document_id=None,
        document_name=kw.get("document_name", "design.md"),
        score=score,
    )


async def run_answer(
    llm: FakeLLM, chunks: list[RetrievedChunk] | Exception
) -> tuple[Any, list[str]]:
    async def retrieve(project_id: uuid.UUID, query: str) -> list[RetrievedChunk]:
        if isinstance(chunks, Exception):
            raise chunks
        return chunks

    deltas: list[str] = []

    async def on_delta(text: str) -> None:
        deltas.append(text)

    result = await AnswerGenerator(llm, retrieve).generate(
        CTX, [], "How do consumers stay idempotent?", on_delta
    )
    return result, deltas


async def test_answer_streams_text_and_maps_evidence() -> None:
    kid = uuid.uuid4()
    result, deltas = await run_answer(
        FakeLLM(), [chunk("Consumers dedupe with an outbox table. More text.", id=kid)]
    )
    assert "".join(deltas).strip() == result.text
    assert result.text == "In that project, Consumers dedupe with an outbox table."
    assert result.missing_information == []
    [evidence] = result.evidence
    assert evidence["label"] == "E1" and evidence["knowledge_id"] == str(kid)
    assert evidence["source"] == "Document: design.md — Messaging"
    assert result.first_token_ms is not None and result.total_ms >= 0


async def test_answer_without_evidence_reports_missing_information() -> None:
    llm = FakeLLM()
    result, _ = await run_answer(llm, [])
    assert result.text.startswith("Sure. Card payments for merchants")
    assert "(no matching documents)" in llm.stream_calls[0]


async def test_retrieval_failure_still_answers() -> None:
    result, _ = await run_answer(FakeLLM(), RuntimeError("db down"))
    assert result.text and result.evidence == []


async def test_field_evidence_is_labelled_by_field() -> None:
    result, _ = await run_answer(
        FakeLLM(),
        [
            chunk(
                "Architecture: Modular monolith.",
                source_type=KnowledgeSourceType.PROJECT_FIELD,
                source_ref="architecture",
                document_name=None,
            )
        ],
    )
    assert result.evidence[0]["source"] == "Project: Architecture"


async def test_fake_llm_handles_multiline_labelled_evidence() -> None:
    result, _ = await run_answer(
        FakeLLM(),
        [
            chunk(
                "Overview:\nDouble-entry ledger for refunds. Second sentence.",
                source_ref="overview",
            )
        ],
    )
    assert result.text == "In that project, Double-entry ledger for refunds."

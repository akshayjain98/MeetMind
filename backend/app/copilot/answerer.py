import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.copilot.context import CopilotContext
from app.copilot.prompts import LOOKUP_SYSTEM, Evidence, Line, answer_prompt, answer_system
from app.copilot.streaming import MetaSplitter
from app.core.logging import get_logger
from app.models import KnowledgeSourceType
from app.providers.llm import LLMProvider
from app.rag.project_fields import FIELD_LABELS
from app.rag.retriever import RetrievedChunk

logger = get_logger(__name__)

Retrieve = Callable[[uuid.UUID, str], Awaitable[list[RetrievedChunk]]]
OnDelta = Callable[[str], Awaitable[None]]

EXCERPT_CHARS = 300


@dataclass
class AnswerResult:
    text: str
    missing_information: list[str]
    evidence: list[dict[str, Any]] = field(default_factory=list)
    first_token_ms: int | None = None
    total_ms: int = 0


def to_evidence(chunks: list[RetrievedChunk]) -> list[Evidence]:
    evidence = []
    for i, chunk in enumerate(chunks, start=1):
        if chunk.source_type == KnowledgeSourceType.PROJECT_FIELD:
            source = f"Project: {FIELD_LABELS.get(chunk.source_ref or '', chunk.source_ref)}"
        else:
            ref = f" — {chunk.source_ref}" if chunk.source_ref else ""
            source = f"Document: {chunk.document_name}{ref}"
        evidence.append(
            Evidence(
                label=f"E{i}",
                knowledge_id=str(chunk.id),
                source=source,
                text=chunk.content,
                score=chunk.score,
                source_type=chunk.source_type.value,
                source_ref=chunk.source_ref,
                document_name=chunk.document_name,
            )
        )
    return evidence


def evidence_payload(item: Evidence) -> dict[str, Any]:
    excerpt = item.text if len(item.text) <= EXCERPT_CHARS else item.text[:EXCERPT_CHARS] + "…"
    return {
        "label": item.label,
        "knowledge_id": item.knowledge_id,
        "source": item.source,
        "source_type": item.source_type,
        "source_ref": item.source_ref,
        "document_name": item.document_name,
        "score": item.score,
        "excerpt": excerpt,
    }


class AnswerGenerator:
    def __init__(
        self,
        llm: LLMProvider,
        retrieve: Retrieve,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._llm = llm
        self._retrieve = retrieve
        self._clock = clock

    async def warm_up(self) -> None:
        await self._llm.warm_up()

    async def retrieve(self, project_id: uuid.UUID, query: str) -> list[RetrievedChunk]:
        """Evidence for a question. Never raises: no evidence is better than no answer, since
        profile and project facts still apply."""
        try:
            return await self._retrieve(project_id, query)
        except Exception:
            logger.warning("answer_retrieval_failed", exc_info=True)
            return []

    async def generate(
        self,
        context: CopilotContext,
        history: list[Line],
        question: str,
        on_delta: OnDelta,
        *,
        chunks: list[RetrievedChunk] | None = None,
        length: str | None = None,
        lookup: bool = False,
        category: str | None = None,
    ) -> AnswerResult:
        """``chunks``: evidence already retrieved for this question (the copilot fetches it while
        detection runs). Retrieved here when not given. ``length``: overrides the profile's.
        ``lookup``: a fact the user typed to check silently, answered tersely, not as speech.
        ``category``: the detected question type, for its outline format if it has one."""
        started = self._clock()
        if chunks is None:
            chunks = await self.retrieve(context.project_id, question)
        evidence = to_evidence(chunks)

        splitter = MetaSplitter()
        first_token_ms: int | None = None
        async for chunk in self._llm.stream_text(
            system=LOOKUP_SYSTEM if lookup else answer_system(context.answer_style),
            prompt=answer_prompt(
                context, evidence, history, question, length=length, category=category
            ),
        ):
            visible = splitter.feed(chunk)
            if visible:
                if first_token_ms is None:
                    first_token_ms = round((self._clock() - started) * 1000)
                await on_delta(visible)
        text, tail = splitter.finish()
        if tail:
            await on_delta(tail)
        meta = splitter.meta()
        used = [e for e in evidence if e.label in set(meta.evidence_labels)]
        return AnswerResult(
            text=text,
            missing_information=meta.missing_information,
            evidence=[evidence_payload(e) for e in used],
            first_token_ms=first_token_ms,
            total_ms=round((self._clock() - started) * 1000),
        )

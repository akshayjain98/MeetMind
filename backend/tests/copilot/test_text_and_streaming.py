import pytest

from app.copilot.prompts import META_DELIMITER
from app.copilot.streaming import MetaSplitter
from app.copilot.text import (
    is_backchannel,
    looks_like_question,
    normalize_question,
    question_hash,
    similarity,
)


@pytest.mark.parametrize(
    "text",
    [
        "How did you design the ledger?",
        "So, why did you choose Kafka",
        "Tell me about the hardest bug you fixed",
        "Walk me through the deployment pipeline",
        "um can you explain the outbox pattern",
        # Contractions and polite requests, with no question mark from transcription.
        "What's your experience with Kafka",
        "How's the deployment handled",
        "So I'd like to hear about your caching layer",
        "I want to know more about the migration",
    ],
)
def test_questions(text: str) -> None:
    assert looks_like_question(text)


@pytest.mark.parametrize(
    "text",
    [
        "Great, thanks.",
        "Okay",
        "We use Kafka at our company as well.",
        "Mm hmm",
        "",
        "I want to tell you a bit about the team",
    ],
)
def test_not_questions(text: str) -> None:
    assert not looks_like_question(text)


@pytest.mark.parametrize("text", ["Okay.", "Great!", "thank you", "Mm hmm", "Right right"])
def test_backchannels(text: str) -> None:
    assert is_backchannel(text)


def test_short_question_is_not_a_backchannel() -> None:
    assert not is_backchannel("Why Kafka?")


def test_normalization_and_hash() -> None:
    assert normalize_question("Um, so — How did you SCALE it?") == "how did you scale it"
    assert question_hash("How did you scale it?") == question_hash("so how did you scale it")


def test_similarity() -> None:
    assert (
        similarity("How did you scale the ledger?", "How did you scale the ledger service?") > 0.6
    )
    assert similarity("How did you scale the ledger?", "Why did you pick Kafka?") < 0.3
    assert similarity("Why?", "why") == 1.0


def test_splitter_hides_delimiter_split_across_chunks() -> None:
    splitter = MetaSplitter()
    text = "I designed the ledger service."
    stream = (
        text
        + "\n"
        + META_DELIMITER
        + '\n{"missing_information": ["team size"], "evidence": ["E2"]}'
    )
    shown = "".join(splitter.feed(stream[i : i + 5]) for i in range(0, len(stream), 5))
    final, tail = splitter.finish()
    assert META_DELIMITER not in shown + tail
    assert (shown + tail).strip() == text
    assert final == text
    meta = splitter.meta()
    assert meta.missing_information == ["team size"]
    assert meta.evidence_labels == ["E2"]


def test_splitter_without_meta_flushes_everything() -> None:
    splitter = MetaSplitter()
    shown = splitter.feed("Short answer")
    final, tail = splitter.finish()
    assert shown + tail == "Short answer"
    assert final == "Short answer"
    assert splitter.meta().missing_information == []


def test_splitter_tolerates_bad_meta() -> None:
    splitter = MetaSplitter()
    splitter.feed(f"Answer\n{META_DELIMITER}\n```json\nnot json```")
    splitter.finish()
    assert splitter.meta().evidence_labels == []

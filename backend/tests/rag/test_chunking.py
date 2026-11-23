import itertools

import pytest

from app.rag.chunking import chunk_sections
from app.rag.extraction import Section


def chunks(text: str, size: int = 100, overlap: int = 20, label: str | None = "s"):  # type: ignore[no-untyped-def]
    return chunk_sections([Section(label, text)], size=size, overlap=overlap)


def test_short_text_is_one_chunk() -> None:
    result = chunks("Hello world.")
    assert [(c.index, c.source_ref, c.text) for c in result] == [(0, "s", "Hello world.")]


def test_never_exceeds_size() -> None:
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 30 for i in range(20))
    result = chunks(text, size=120, overlap=30)
    assert len(result) > 5
    assert all(len(c.text) <= 120 for c in result)


def test_paragraphs_are_packed_together_when_they_fit() -> None:
    result = chunks("A one.\n\nB two.\n\nC three.", size=100)
    assert len(result) == 1
    assert result[0].text == "A one.\n\nB two.\n\nC three."


def test_overlap_repeats_tail_of_previous_chunk() -> None:
    paragraphs = [f"Sentence number {i} talks about topic {i}." for i in range(10)]
    result = chunks("\n\n".join(paragraphs), size=120, overlap=40)
    for previous, current in itertools.pairwise(result):
        tail_words = previous.text.split()[-2:]
        assert " ".join(tail_words) in current.text


def test_long_sentence_and_long_word_are_hard_split() -> None:
    result = chunks("x" * 250 + " tail", size=100, overlap=0)
    assert all(len(c.text) <= 100 for c in result)
    assert "".join(c.text.replace(" ", "") for c in result).startswith("x" * 250)


def test_indexes_are_sequential_across_sections() -> None:
    result = chunk_sections(
        [Section("page 1", "One."), Section("page 2", "Two.")], size=100, overlap=10
    )
    assert [(c.index, c.source_ref) for c in result] == [(0, "page 1"), (1, "page 2")]


def test_deterministic() -> None:
    text = "\n\n".join("lorem ipsum dolor sit amet " * 8 for _ in range(6))
    assert chunks(text, 150, 30) == chunks(text, 150, 30)


def test_overlap_must_be_smaller_than_size() -> None:
    with pytest.raises(ValueError):
        chunks("x", size=100, overlap=100)

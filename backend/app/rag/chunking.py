"""Split sections into overlapping, paragraph-aware chunks.

Packs whole paragraphs up to ``size`` characters. Oversized paragraphs are split on sentences, and
oversized sentences on word boundaries. Each new chunk repeats the tail of the previous one
(``overlap`` characters, cut at a word boundary), so facts that straddle a boundary are still
retrievable. Deterministic: the same input always gives the same chunks.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.rag.extraction import Section

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Chunk:
    index: int
    source_ref: str | None
    text: str


def chunk_sections(sections: Iterable[Section], *, size: int, overlap: int) -> list[Chunk]:
    if overlap >= size:
        raise ValueError("overlap must be smaller than size")
    chunks: list[Chunk] = []
    for section in sections:
        for text in _chunk_text(section.text, size, overlap):
            chunks.append(Chunk(index=len(chunks), source_ref=section.label, text=text))
    return chunks


def _chunk_text(text: str, size: int, overlap: int) -> list[str]:
    pieces = [p for para in re.split(r"\n\s*\n", text) for p in _fit(para.strip(), size) if p]
    out: list[str] = []
    current = ""
    for piece in pieces:
        candidate = f"{current}\n\n{piece}" if current else piece
        if len(candidate) <= size:
            current = candidate
            continue
        if current:
            out.append(current)
            tail = _tail(current, overlap)
            current = f"{tail}\n\n{piece}" if tail and len(tail) + len(piece) + 2 <= size else piece
        else:
            current = piece
    if current:
        out.append(current)
    return out


def _fit(paragraph: str, size: int) -> list[str]:
    """Break a paragraph into pieces no longer than ``size``."""
    if len(paragraph) <= size:
        return [paragraph]
    pieces: list[str] = []
    current = ""
    for sentence in _SENTENCE_END.split(paragraph):
        for part in _hard_split(sentence, size):
            candidate = f"{current} {part}" if current else part
            if len(candidate) <= size:
                current = candidate
            else:
                pieces.append(current)
                current = part
    if current:
        pieces.append(current)
    return pieces


def _hard_split(sentence: str, size: int) -> list[str]:
    if len(sentence) <= size:
        return [sentence]
    parts, current = [], ""
    for word in sentence.split(" "):
        while len(word) > size:  # a single absurdly long "word"
            if current:
                parts.append(current)
                current = ""
            parts.append(word[:size])
            word = word[size:]
        candidate = f"{current} {word}" if current else word
        if len(candidate) <= size:
            current = candidate
        else:
            parts.append(current)
            current = word
    if current:
        parts.append(current)
    return parts


def _tail(text: str, overlap: int) -> str:
    if overlap <= 0 or len(text) <= overlap:
        return "" if overlap <= 0 else text
    tail = text[-overlap:]
    space = tail.find(" ")
    return tail[space + 1 :] if 0 <= space < len(tail) - 1 else tail

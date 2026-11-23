from pathlib import Path

import pytest

from app.rag import extraction
from app.rag.extraction import (
    DocumentKind,
    ExtractionError,
    UnsupportedFileError,
    detect_kind,
    extract_sections,
    normalize_text,
)
from tests.rag.fixtures import make_docx, make_encrypted_pdf, make_pdf


@pytest.mark.parametrize(
    ("name", "head", "kind", "ext"),
    [
        ("a.pdf", b"%PDF-1.7", DocumentKind.PDF, ".pdf"),
        ("A.PDF", b"%PDF-1.4", DocumentKind.PDF, ".pdf"),
        ("a.docx", b"PK\x03\x04", DocumentKind.DOCX, ".docx"),
        ("notes.md", b"# hi", DocumentKind.MARKDOWN, ".md"),
        ("notes.markdown", b"# hi", DocumentKind.MARKDOWN, ".markdown"),
        ("a.txt", b"hello", DocumentKind.TEXT, ".txt"),
    ],
)
def test_detect_kind_accepts(name: str, head: bytes, kind: DocumentKind, ext: str) -> None:
    assert detect_kind(name, head) == (kind, ext)


@pytest.mark.parametrize(
    ("name", "head"),
    [
        ("malware.exe", b"MZ"),
        ("a.html", b"<html>"),
        ("noext", b"hello"),
        ("fake.pdf", b"hello"),  # extension says PDF, content doesn't
        ("fake.docx", b"%PDF-1.4"),
    ],
)
def test_detect_kind_rejects(name: str, head: bytes) -> None:
    with pytest.raises(UnsupportedFileError):
        detect_kind(name, head)


def test_normalize_text() -> None:
    raw = "Line\u00a0one\t\twith   spaces\r\n\r\n\r\n\r\nNext\x07 line  "
    assert normalize_text(raw) == "Line one with spaces\n\nNext line"


def test_text_file(tmp_path: Path) -> None:
    path = tmp_path / "a.txt"
    path.write_bytes("\ufeffHello  café\n".encode())
    assert extract_sections(path, DocumentKind.TEXT)[0].text == "Hello café"


@pytest.mark.parametrize(
    ("data", "message"),
    [(b"bin\x00ary", "binary"), ("caf\u00e9".encode("latin-1"), "UTF-8"), (b"  \n ", "No text")],
)
def test_bad_text_files(tmp_path: Path, data: bytes, message: str) -> None:
    path = tmp_path / "a.txt"
    path.write_bytes(data)
    with pytest.raises(ExtractionError, match=message):
        extract_sections(path, DocumentKind.TEXT)


def test_markdown_sections_follow_headings_but_not_code_fences(tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_text(
        "Intro\n\n# Architecture\nKafka.\n```\n# not a heading\n```\n## Testing\nPytest.\n"
    )
    sections = extract_sections(path, DocumentKind.MARKDOWN)
    assert [s.label for s in sections] == [None, "Architecture", "Testing"]
    assert "# not a heading" in sections[1].text


def test_pdf_pages_become_sections(tmp_path: Path) -> None:
    path = tmp_path / "a.pdf"
    path.write_bytes(make_pdf(["Ledger service design", "Kafka retention policy"]))
    sections = extract_sections(path, DocumentKind.PDF)
    assert [s.label for s in sections] == ["page 1", "page 2"]
    assert "Ledger service design" in sections[0].text


def test_encrypted_pdf_rejected(tmp_path: Path) -> None:
    path = tmp_path / "a.pdf"
    path.write_bytes(make_encrypted_pdf())
    with pytest.raises(ExtractionError, match="password"):
        extract_sections(path, DocumentKind.PDF)


def test_corrupt_pdf_rejected(tmp_path: Path) -> None:
    path = tmp_path / "a.pdf"
    path.write_bytes(b"%PDF-1.4\ngarbage")
    with pytest.raises(ExtractionError):
        extract_sections(path, DocumentKind.PDF)


def test_docx_headings_and_tables(tmp_path: Path) -> None:
    path = tmp_path / "a.docx"
    make_docx(path)
    sections = extract_sections(path, DocumentKind.DOCX)
    labels = [s.label for s in sections]
    assert labels[:2] == ["Architecture", "Deployment"]
    assert "table 1" in labels
    assert "Ledger | Alice" in sections[labels.index("table 1")].text


def test_docx_zip_bomb_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "a.docx"
    make_docx(path)
    monkeypatch.setattr(extraction, "MAX_DOCX_UNCOMPRESSED_BYTES", 1_000)
    with pytest.raises(ExtractionError, match="unreasonable size"):
        extract_sections(path, DocumentKind.DOCX)


def test_zip_that_is_not_a_docx(tmp_path: Path) -> None:
    import zipfile

    path = tmp_path / "a.docx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("hello.txt", "hi")
    with pytest.raises(ExtractionError, match="not a Word"):
        extract_sections(path, DocumentKind.DOCX)


def test_too_much_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extraction, "MAX_EXTRACTED_CHARS", 10)
    path = tmp_path / "a.txt"
    path.write_text("x" * 11)
    with pytest.raises(ExtractionError, match="too much text"):
        extract_sections(path, DocumentKind.TEXT)

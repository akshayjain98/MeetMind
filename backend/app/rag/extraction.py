"""Validate uploaded files and extract their text as labelled sections.

Supported: PDF, DOCX, Markdown, plain text. The type is decided by extension and confirmed by
content (magic bytes / structure); the client's Content-Type is ignored. Hard limits guard against
decompression bombs and pathological files.
"""

import re
import unicodedata
import zipfile
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from app.core.errors import AppError

MAX_PDF_PAGES = 1_000
MAX_EXTRACTED_CHARS = 2_000_000
MAX_DOCX_UNCOMPRESSED_BYTES = 100_000_000
MAX_DOCX_ENTRIES = 5_000


class UnsupportedFileError(AppError):
    status_code = 415
    code = "unsupported_media_type"


class ExtractionError(Exception):
    """File was accepted but its text couldn't be extracted. The message is user-safe."""


class DocumentKind(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    MARKDOWN = "markdown"
    TEXT = "text"


CONTENT_TYPES = {
    DocumentKind.PDF: "application/pdf",
    DocumentKind.DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    DocumentKind.MARKDOWN: "text/markdown",
    DocumentKind.TEXT: "text/plain",
}
_EXTENSIONS = {
    ".pdf": DocumentKind.PDF,
    ".docx": DocumentKind.DOCX,
    ".md": DocumentKind.MARKDOWN,
    ".markdown": DocumentKind.MARKDOWN,
    ".txt": DocumentKind.TEXT,
}
ALLOWED_EXTENSIONS = tuple(_EXTENSIONS)


@dataclass(frozen=True)
class Section:
    label: str | None  # e.g. "page 3" or a heading; used as the chunk's source_ref
    text: str


def detect_kind(filename: str, head: bytes) -> tuple[DocumentKind, str]:
    """Return (kind, normalized extension), or raise UnsupportedFileError."""
    ext = Path(filename).suffix.lower()
    kind = _EXTENSIONS.get(ext)
    if kind is None:
        allowed = ", ".join(ALLOWED_EXTENSIONS)
        raise UnsupportedFileError(f"Unsupported file type. Allowed: {allowed}.")
    if kind is DocumentKind.PDF and not head.startswith(b"%PDF-"):
        raise UnsupportedFileError("File content is not a PDF.")
    if kind is DocumentKind.DOCX and not head.startswith(b"PK\x03\x04"):
        raise UnsupportedFileError("File content is not a Word (.docx) document.")
    return kind, ".markdown" if ext == ".markdown" else ext


def extract_sections(path: Path, kind: DocumentKind) -> list[Section]:
    """Blocking (CPU/IO): call via ``asyncio.to_thread``."""
    match kind:
        case DocumentKind.PDF:
            sections = _extract_pdf(path)
        case DocumentKind.DOCX:
            sections = _extract_docx(path)
        case DocumentKind.MARKDOWN:
            sections = _split_markdown(_read_text(path))
        case DocumentKind.TEXT:
            sections = [Section(None, _read_text(path))]

    cleaned = [Section(s.label, normalize_text(s.text)) for s in sections]
    cleaned = [s for s in cleaned if s.text]
    total = sum(len(s.text) for s in cleaned)
    if total == 0:
        raise ExtractionError("No text could be extracted (scanned PDFs need OCR first).")
    if total > MAX_EXTRACTED_CHARS:
        raise ExtractionError(
            f"Document contains too much text ({total:,} characters; limit "
            f"{MAX_EXTRACTED_CHARS:,})."
        )
    return cleaned


# ------------------------------------------------------------------ text helpers

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SPACES = re.compile("[ \t\u00a0]+")  # space, tab, no-break space
_BLANK_LINES = re.compile(r"\n{3,}")


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text)
    text = "\n".join(_SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return _BLANK_LINES.sub("\n\n", text).strip()


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    if b"\x00" in raw:
        raise ExtractionError("File looks binary, not text.")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ExtractionError("Text files must be UTF-8 encoded.") from exc


_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


def _split_markdown(text: str) -> list[Section]:
    sections: list[Section] = []
    label: str | None = None
    buffer: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        match = None if in_fence else _HEADING.match(line)
        if match:
            if buffer:
                sections.append(Section(label, "\n".join(buffer)))
            label, buffer = match.group(2), [line]
        else:
            buffer.append(line)
    if buffer:
        sections.append(Section(label, "\n".join(buffer)))
    return sections


# ------------------------------------------------------------------ PDF


def _extract_pdf(path: Path) -> list[Section]:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractionError("PDF is password-protected.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ExtractionError(f"PDF has more than {MAX_PDF_PAGES} pages.")
        sections, total = [], 0
        for number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            total += len(text)
            if total > MAX_EXTRACTED_CHARS * 2:  # stop early; precise check happens later
                break
            sections.append(Section(f"page {number}", text))
        return sections
    except ExtractionError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        raise ExtractionError("PDF could not be read (it may be corrupt).") from exc


# ------------------------------------------------------------------ DOCX


def _check_zip(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_DOCX_ENTRIES:
                raise ExtractionError("Word document has too many internal parts.")
            if sum(i.file_size for i in infos) > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise ExtractionError("Word document expands to an unreasonable size.")
            if "word/document.xml" not in archive.namelist():
                raise ExtractionError("File is not a Word (.docx) document.")
    except zipfile.BadZipFile as exc:
        raise ExtractionError("Word document is corrupt.") from exc


def _extract_docx(path: Path) -> list[Section]:
    _check_zip(path)  # before python-docx inflates anything
    import docx

    try:
        document = docx.Document(str(path))
    except Exception as exc:
        raise ExtractionError("Word document could not be read.") from exc

    sections: list[Section] = []
    label: str | None = None
    buffer: list[str] = []
    for paragraph in document.paragraphs:
        style = (paragraph.style.name if paragraph.style is not None else "") or ""
        if style.startswith("Heading") and paragraph.text.strip():
            if buffer:
                sections.append(Section(label, "\n".join(buffer)))
            label, buffer = paragraph.text.strip(), [paragraph.text]
        else:
            buffer.append(paragraph.text)
    if buffer:
        sections.append(Section(label, "\n".join(buffer)))
    for index, table in enumerate(document.tables, start=1):
        rows = [" | ".join(cell.text.strip() for cell in row.cells) for row in table.rows]
        sections.append(Section(f"table {index}", "\n".join(rows)))
    return sections

import stat
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from app.services.documents import display_filename
from app.storage.files import LocalFileStorage, PayloadTooLargeError


async def stream(*parts: bytes) -> AsyncIterator[bytes]:
    for part in parts:
        yield part


async def test_stage_hashes_and_captures_head(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    staged = await storage.stage(stream(b"%PD", b"F-1.4 rest"), max_bytes=100)
    assert staged.size == 13
    assert staged.head == b"%PDF-1.4"
    import hashlib

    assert staged.sha256 == hashlib.sha256(b"%PDF-1.4 rest").hexdigest()


async def test_stage_enforces_limit_and_cleans_up(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    with pytest.raises(PayloadTooLargeError):
        await storage.stage(stream(b"x" * 60, b"x" * 60), max_bytes=100)
    assert list((tmp_path / "uploads" / ".staging").iterdir()) == []


async def test_commit_uses_generated_name_and_private_permissions(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    project_id = uuid.uuid4()
    staged = await storage.stage(stream(b"hello"), max_bytes=100)
    stored = storage.commit(staged, project_id, ".txt")
    path = storage.resolve(stored)
    assert stored.startswith(f"uploads/{project_id}/") and stored.endswith(".txt")
    assert path.read_bytes() == b"hello"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    storage.delete_project(project_id)
    assert not path.exists()


@pytest.mark.parametrize("stored", ["../secret", "uploads/../../etc/passwd", "/etc/passwd"])
def test_resolve_refuses_escapes(tmp_path: Path, stored: str) -> None:
    with pytest.raises(ValueError):
        LocalFileStorage(tmp_path).resolve(stored)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("report.pdf", "report.pdf"),
        ("../../etc/passwd.txt", "passwd.txt"),
        ("C:\\Users\\me\\notes.md", "notes.md"),
        ("bad\x00name\x1f.txt", "badname.txt"),
        ("", "document"),
        (None, "document"),
    ],
)
def test_display_filename(raw: str | None, expected: str) -> None:
    assert display_filename(raw) == expected


def test_display_filename_truncates_but_keeps_extension() -> None:
    name = display_filename("a" * 300 + ".pdf")
    assert len(name) <= 255
    assert name.endswith(".pdf")

"""Local file storage for uploads.

Layout: ``<data_dir>/uploads/<project_id>/<uuid><ext>``. Names are always server-generated; the
client's filename is display metadata only and never touches the filesystem. Directories are 0700,
files 0600.
"""

import asyncio
import hashlib
import os
import shutil
import tempfile
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

from app.core.errors import AppError


class PayloadTooLargeError(AppError):
    status_code = 413
    code = "content_too_large"


@dataclass(frozen=True)
class StagedFile:
    path: Path
    size: int
    sha256: str
    head: bytes  # first bytes, for magic-number checks


class LocalFileStorage:
    HEAD_BYTES = 8

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = Path(data_dir).resolve()
        self._uploads = self._data_dir / "uploads"
        self._staging = self._uploads / ".staging"

    async def stage(self, chunks: AsyncIterator[bytes], *, max_bytes: int) -> StagedFile:
        """Stream into a staging file while hashing and enforcing the size cap."""
        self._staging.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, name = tempfile.mkstemp(dir=self._staging)
        path = Path(name)
        digest, size, head = hashlib.sha256(), 0, b""
        try:
            with os.fdopen(fd, "wb") as out:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > max_bytes:
                        raise PayloadTooLargeError(
                            f"File is larger than the {max_bytes // 1_000_000} MB limit."
                        )
                    if len(head) < self.HEAD_BYTES:
                        head += chunk[: self.HEAD_BYTES - len(head)]
                    digest.update(chunk)
                    await asyncio.to_thread(out.write, chunk)  # keep disk I/O off the loop
        except BaseException:
            await asyncio.to_thread(path.unlink, missing_ok=True)
            raise
        return StagedFile(path=path, size=size, sha256=digest.hexdigest(), head=head)

    def commit(self, staged: StagedFile, project_id: uuid.UUID, extension: str) -> str:
        """Move a staged file into place and return its path relative to the data dir."""
        target_dir = self._uploads / str(project_id)
        target_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = target_dir / f"{uuid.uuid4().hex}{extension}"
        os.replace(staged.path, target)  # same filesystem: atomic
        target.chmod(0o600)
        return str(target.relative_to(self._data_dir))

    def discard(self, staged: StagedFile) -> None:
        staged.path.unlink(missing_ok=True)

    def resolve(self, stored_path: str) -> Path:
        """Absolute path for a stored file, refusing anything that escapes the uploads dir."""
        path = (self._data_dir / stored_path).resolve()
        if not path.is_relative_to(self._uploads):
            raise ValueError("stored path escapes the uploads directory")
        return path

    def delete(self, stored_path: str) -> None:
        self.resolve(stored_path).unlink(missing_ok=True)

    def delete_project(self, project_id: uuid.UUID) -> None:
        shutil.rmtree(self._uploads / str(project_id), ignore_errors=True)

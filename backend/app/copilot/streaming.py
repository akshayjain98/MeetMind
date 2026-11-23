"""Split a streamed answer into the visible text and the trailing metadata block."""

import json
from dataclasses import dataclass, field

from app.copilot.prompts import META_DELIMITER


@dataclass
class AnswerMeta:
    missing_information: list[str] = field(default_factory=list)
    evidence_labels: list[str] = field(default_factory=list)


class MetaSplitter:
    """Feed streamed chunks; get back only the text that's safe to show.

    A tail as long as the delimiter is held back, so a delimiter split across chunks never leaks
    to the user.
    """

    def __init__(self) -> None:
        self._buffer = ""
        self._shown = 0
        self._meta: str | None = None

    def feed(self, chunk: str) -> str:
        if self._meta is not None:
            self._meta += chunk
            return ""
        self._buffer += chunk
        index = self._buffer.find(META_DELIMITER)
        if index >= 0:
            self._meta = self._buffer[index + len(META_DELIMITER) :]
            visible_end = index
        else:
            visible_end = max(self._shown, len(self._buffer) - (len(META_DELIMITER) - 1))
        out = self._buffer[self._shown : visible_end]
        self._shown = visible_end
        return out

    def finish(self) -> tuple[str, str]:
        """Flush whatever is held back (no delimiter came) and return (text, flushed tail)."""
        if self._meta is None:
            tail = self._buffer[self._shown :]
            self._shown = len(self._buffer)
            return self._buffer.strip(), tail
        return self._buffer[: self._buffer.find(META_DELIMITER)].strip(), ""

    def meta(self) -> AnswerMeta:
        if not self._meta:
            return AnswerMeta()
        raw = self._meta.strip().strip("`").removeprefix("json").strip()
        try:
            data = json.loads(raw[raw.find("{") : raw.rfind("}") + 1])
        except (ValueError, TypeError):
            return AnswerMeta()
        missing = [str(m).strip() for m in data.get("missing_information") or [] if str(m).strip()]
        labels = [str(e).strip() for e in data.get("evidence") or [] if str(e).strip()]
        return AnswerMeta(missing_information=missing[:10], evidence_labels=labels)

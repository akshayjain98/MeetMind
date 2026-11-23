import uuid
from typing import Protocol


class Replaceable(Protocol):
    async def replace(self) -> None: ...
    async def end_remotely(self) -> None: ...


class SessionRegistry:
    """At most one live connection per meeting. A newer connection (e.g. a reconnect after a
    network blip the server hasn't noticed yet) takes over and the old one is closed."""

    def __init__(self) -> None:
        self._sessions: dict[uuid.UUID, Replaceable] = {}

    async def claim(self, meeting_id: uuid.UUID, session: Replaceable) -> None:
        previous = self._sessions.get(meeting_id)
        self._sessions[meeting_id] = session
        if previous is not None and previous is not session:
            await previous.replace()

    def release(self, meeting_id: uuid.UUID, session: Replaceable) -> None:
        if self._sessions.get(meeting_id) is session:
            del self._sessions[meeting_id]

    def is_active(self, meeting_id: uuid.UUID) -> bool:
        return meeting_id in self._sessions

    async def end(self, meeting_id: uuid.UUID) -> None:
        """The meeting was ended through REST: tell the live connection, if any."""
        session = self._sessions.get(meeting_id)
        if session is not None:
            await session.end_remotely()

import itertools
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol


class Replaceable(Protocol):
    # When the connection arrived: of two connections to one meeting, the later one wins.
    order: int

    async def replace(self) -> None: ...
    async def end_remotely(self) -> None: ...
    async def adopt(self, items: list["HandedOver"]) -> None: ...


class Superseded(Exception):
    """A newer connection to the meeting already took over: this one is stale."""


@dataclass(frozen=True)
class HandedOver:
    """Something the interviewer said that a closed connection couldn't act on in time: a
    transcript segment, and when its speech ended (monotonic s), if known."""

    segment: Any  # TranscriptSegment; kept loose so the registry stays free of ORM imports
    speech_ended_at: float | None
    at: float


class SessionRegistry:
    """At most one live connection per meeting. A newer connection (e.g. a reconnect after a
    network blip the server hasn't noticed yet) takes over and the old one is closed.

    It also carries over what a closing connection heard but couldn't answer (the question asked
    just before a network blip), to whichever connection serves the meeting next.
    """

    # Older than this when the next connection arrives, a question is no longer worth answering.
    HANDOVER_MAX_AGE_S = 60.0

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._sessions: dict[uuid.UUID, Replaceable] = {}
        self._handover: dict[uuid.UUID, list[HandedOver]] = {}
        self._order = itertools.count(1)
        self._clock = clock

    def next_order(self) -> int:
        return next(self._order)

    async def claim(self, meeting_id: uuid.UUID, session: Replaceable) -> None:
        """Make ``session`` the meeting's connection. Raises Superseded if a newer connection
        already holds it: a slow, abandoned attempt must not knock out the one that replaced it."""
        previous = self._sessions.get(meeting_id)
        if previous is not None and previous is not session and previous.order > session.order:
            raise Superseded
        self._sessions[meeting_id] = session
        if previous is not None and previous is not session:
            await previous.replace()
        waiting = self._handover.pop(meeting_id, [])
        fresh = [h for h in waiting if self._clock() - h.at <= self.HANDOVER_MAX_AGE_S]
        if fresh:
            await session.adopt(fresh)

    def release(self, meeting_id: uuid.UUID, session: Replaceable) -> None:
        if self._sessions.get(meeting_id) is session:
            del self._sessions[meeting_id]

    def is_active(self, meeting_id: uuid.UUID) -> bool:
        return meeting_id in self._sessions

    async def hand_over(
        self, meeting_id: uuid.UUID, segment: Any, speech_ended_at: float | None = None
    ) -> None:
        """A closing connection heard this but won't act on it: give it to the meeting's current
        connection, or keep it for the next one."""
        now = self._clock()
        item = HandedOver(segment, speech_ended_at, now)
        current = self._sessions.get(meeting_id)
        if current is not None:
            await current.adopt([item])
            return
        # Meetings nobody came back to: don't keep their leftovers forever.
        for stale in [
            m for m, items in self._handover.items() if now - items[-1].at > self.HANDOVER_MAX_AGE_S
        ]:
            del self._handover[stale]
        self._handover.setdefault(meeting_id, []).append(item)

    def forget(self, meeting_id: uuid.UUID) -> None:
        """The meeting ended: nothing left to answer."""
        self._handover.pop(meeting_id, None)

    async def end(self, meeting_id: uuid.UUID) -> None:
        """The meeting was ended through REST: tell the live connection, if any."""
        self.forget(meeting_id)
        session = self._sessions.get(meeting_id)
        if session is not None:
            await session.end_remotely()

"""One live meeting connection: handshake, audio intake, control messages, stats."""

import asyncio
import contextlib
import json
import time
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.types import Message
from starlette.websockets import WebSocket, WebSocketState

from app.core.errors import AppError
from app.core.logging import get_logger
from app.models import AudioSource, MeetingStatus
from app.realtime.audio import AudioConsumer, AudioConsumerFactory, SourceTracker
from app.realtime.protocol import (
    PROTOCOL_VERSION,
    SAMPLE_RATE,
    AnswerCancelMessage,
    AnswerNowMessage,
    AnswerRedoMessage,
    AskMessage,
    CloseCode,
    PingMessage,
    ProtocolError,
    SourceStateMessage,
    StartMessage,
    StopMessage,
    decode_audio_frame,
    parse_client_message,
)
from app.realtime.registry import HandedOver, SessionRegistry, Superseded
from app.repositories.meeting import MeetingRepository
from app.services.meeting import MeetingService

logger = get_logger(__name__)


class _Closed(Exception):
    """The connection was closed (by us, the peer, or a replacing session)."""


class MeetingSession:
    START_TIMEOUT_S = 10.0
    IDLE_TIMEOUT_S = 30.0  # clients ping every ~10 s even when muted
    STATS_INTERVAL_S = 1.0

    def __init__(
        self,
        websocket: WebSocket,
        *,
        meeting_id: uuid.UUID,
        profile_id: uuid.UUID,
        session_factory: async_sessionmaker[AsyncSession],
        registry: SessionRegistry,
        consumer_factory: AudioConsumerFactory,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ws = websocket
        self._meeting_id = meeting_id
        self._profile_id = profile_id
        self._session_factory = session_factory
        self._registry = registry
        self._consumer_factory = consumer_factory
        self._clock = clock
        self._trackers: dict[AudioSource, SourceTracker] = {}
        self._consumers: list[AudioConsumer] = []
        self._send_lock = asyncio.Lock()
        self._closing = False
        self._ended = False
        self._log = logger.bind(meeting_id=str(meeting_id))
        self.order = registry.next_order()

    async def run(self) -> None:
        await self._ws.accept()
        claimed = False
        try:
            status = await self._meeting_status()
            if status is None:
                raise ProtocolError("Meeting not found.", CloseCode.NOT_FOUND)
            if status == MeetingStatus.ENDED:
                raise ProtocolError("This meeting has ended.", CloseCode.MEETING_ENDED)

            start = await self._await_start()
            await self._begin(start)
            claimed = True
            try:
                await self._registry.claim(self._meeting_id, self)
            except Superseded:
                # A reconnect that arrived after this one already took over (this attempt was
                # slow and the client gave up on it): step aside rather than knock it out.
                self._log.info("meeting_socket_superseded")
                await self._close(CloseCode.REPLACED, "replaced")
                return
            stats = asyncio.create_task(self._stats_loop())
            try:
                await self._receive_loop()
            finally:
                stats.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await stats
        except ProtocolError as exc:
            self._log.info("meeting_socket_rejected", reason=exc.message, code=int(exc.code))
            await self._send(
                {"type": "error", "code": exc.code.name.lower(), "message": exc.message}
            )
            await self._close(exc.code, exc.message)
        except _Closed:
            pass
        finally:
            if claimed:
                self._registry.release(self._meeting_id, self)
            await self._stop_consumers()
            self._log.info("meeting_socket_closed", ended=self._ended)

    async def _stop_consumers(self) -> None:
        """Stop the consumers, downstream first: the copilot stops before transcription drains,
        so nothing transcribed after this point starts an answer on this connection.

        If the meeting goes on (a network blip, a reconnect), the turn the copilot hadn't answered
        yet and whatever transcription still finishes are handed to the meeting's next connection
        instead of being answered into a closed socket."""
        if self._ended:
            self._registry.forget(self._meeting_id)
        else:

            async def hand_over(segment: Any, speech_ended_at: float | None) -> None:
                await self._registry.hand_over(self._meeting_id, segment, speech_ended_at)

            for consumer in self._consumers:
                redirect = getattr(consumer, "hand_over_to", None)
                if redirect is not None:
                    redirect(hand_over)
            for consumer in self._consumers:
                take = getattr(consumer, "take_unfinished", None)
                if take is not None:
                    for segment in take():
                        await self._safely(hand_over(segment, None))
        for consumer in reversed(self._consumers):
            await self._safely(consumer.on_stop(ended=self._ended))

    async def adopt(self, items: list[HandedOver]) -> None:
        """What an earlier connection to this meeting heard but couldn't answer."""
        for consumer in self._consumers:
            handler = getattr(consumer, "adopt", None)
            if handler is not None:
                await self._safely(handler(items))

    async def replace(self) -> None:
        self._log.info("meeting_socket_replaced")
        await self._send({"type": "error", "code": "replaced", "message": "Connected elsewhere."})
        await self._close(CloseCode.REPLACED, "replaced")

    async def end_remotely(self) -> None:
        self._ended = True
        await self._send({"type": "meeting_ended"})
        await self._close(CloseCode.NORMAL, "meeting ended")

    async def _meeting_status(self) -> MeetingStatus | None:
        async with self._session_factory() as db:
            meeting = await MeetingRepository(db).get_owned(self._meeting_id, self._profile_id)
            return meeting.status if meeting else None

    async def _await_start(self) -> StartMessage:
        message = await self._receive(wait_s=self.START_TIMEOUT_S)
        text = message.get("text")
        if text is None:
            raise ProtocolError("First message must be a 'start' control message.")
        parsed = parse_client_message(text)
        if not isinstance(parsed, StartMessage):
            raise ProtocolError("First message must be a 'start' control message.")
        return parsed

    async def _begin(self, start: StartMessage) -> None:
        async with self._session_factory() as db:
            service = MeetingService(db, MeetingRepository(db), self._registry)
            try:
                meeting = await service.get_owned(self._meeting_id, self._profile_id)
                await service.start(meeting, start.sources)
            except AppError as exc:
                raise ProtocolError(exc.message, CloseCode.MEETING_ENDED) from exc
        self._trackers = {s: SourceTracker(s, clock=self._clock) for s in start.sources}
        self._consumers = self._consumer_factory(self._meeting_id, self._send)
        for consumer in self._consumers:
            await self._safely(consumer.on_start(self._meeting_id, list(start.sources)))
        await self._send(
            {
                "type": "ready",
                "meeting_id": str(self._meeting_id),
                "protocol": PROTOCOL_VERSION,
                "sample_rate": SAMPLE_RATE,
                "sources": [s.value for s in start.sources],
            }
        )
        self._log.info("meeting_socket_started", sources=[s.value for s in start.sources])

    async def _receive_loop(self) -> None:
        while True:
            message = await self._receive(wait_s=self.IDLE_TIMEOUT_S)
            data = message.get("bytes")
            if data is not None:
                await self._on_audio(data)
                continue
            text = message.get("text")
            if text is None:
                continue
            parsed = parse_client_message(text)
            if isinstance(parsed, PingMessage):
                await self._send({"type": "pong"})
            elif isinstance(parsed, SourceStateMessage):
                await self._on_source_state(parsed)
            elif isinstance(parsed, StopMessage):
                await self._stop()
                return
            elif isinstance(
                parsed, AnswerCancelMessage | AnswerNowMessage | AnswerRedoMessage | AskMessage
            ):
                for consumer in self._consumers:
                    handler = getattr(consumer, "on_control", None)
                    if handler is not None:
                        await self._safely(handler(parsed))
            else:
                raise ProtocolError("Meeting already started.")

    async def _on_audio(self, data: bytes) -> None:
        frame = decode_audio_frame(data)
        tracker = self._trackers.get(frame.source)
        if tracker is None:
            raise ProtocolError(f"Source '{frame.source.value}' was not announced in 'start'.")
        tracker.record(frame)
        for consumer in self._consumers:
            await self._safely(consumer.on_audio(frame))

    async def _on_source_state(self, message: SourceStateMessage) -> None:
        tracker = self._trackers.get(message.source)
        if tracker is None:
            raise ProtocolError(f"Source '{message.source.value}' was not announced in 'start'.")
        tracker.state = message.state
        self._log.info("source_state", source=message.source.value, state=message.state)
        for consumer in self._consumers:
            await self._safely(consumer.on_source_state(message.source, message.state))

    async def _stop(self) -> None:
        async with self._session_factory() as db:
            service = MeetingService(db, MeetingRepository(db), self._registry)
            meeting = await service.get_owned(self._meeting_id, self._profile_id)
            # Release first so end() doesn't call back into this very session.
            self._registry.release(self._meeting_id, self)
            await service.end(meeting)
        self._ended = True
        await self._send({"type": "meeting_ended"})
        await self._close(CloseCode.NORMAL, "meeting ended")

    async def _stats_loop(self) -> None:
        while True:
            await asyncio.sleep(self.STATS_INTERVAL_S)
            await self._send(
                {
                    "type": "audio_stats",
                    "sources": {s.value: t.snapshot() for s, t in self._trackers.items()},
                }
            )

    async def _receive(self, *, wait_s: float) -> Message:
        if self._closing:
            raise _Closed
        try:
            async with asyncio.timeout(wait_s):
                message = await self._ws.receive()
        except TimeoutError as exc:
            raise ProtocolError("No messages received; closing.", CloseCode.IDLE_TIMEOUT) from exc
        except RuntimeError as exc:  # receive after close
            raise _Closed from exc
        if message["type"] == "websocket.disconnect":
            raise _Closed
        return message

    async def _send(self, payload: dict[str, Any]) -> None:
        if self._closing or self._ws.application_state != WebSocketState.CONNECTED:
            return
        async with self._send_lock:
            with contextlib.suppress(Exception):  # peer may already be gone
                await self._ws.send_text(json.dumps(payload))

    async def _close(self, code: CloseCode, reason: str) -> None:
        if self._closing:
            return
        self._closing = True
        if self._ws.application_state == WebSocketState.CONNECTED:
            async with self._send_lock:
                with contextlib.suppress(Exception):
                    await self._ws.close(code=int(code), reason=reason[:120])

    async def _safely(self, awaitable: Any) -> None:
        """A misbehaving consumer must not kill the connection; report it and carry on."""
        try:
            await awaitable
        except Exception:
            self._log.exception("audio_consumer_failed")
            await self._send(
                {"type": "error", "code": "consumer_failed", "message": "Audio processing error."}
            )

"""Pure-ASGI middleware (works for HTTP and WebSocket, and doesn't buffer streaming responses)."""

import re
import time
import uuid

import structlog
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_body
from app.core.logging import get_logger

access_logger = get_logger("meetmind.access")

REQUEST_ID_HEADER = "x-request-id"
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


class RequestContextMiddleware:
    """Assigns a request id, binds it to the log context, echoes it back, and logs access.

    Context vars are bound (not reset on exit), so the outermost 500 handler still sees the
    request id. Each request runs in its own task, so values never leak between requests.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get(REQUEST_ID_HEADER, "")
        request_id = incoming if _VALID_REQUEST_ID.match(incoming) else uuid.uuid4().hex
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)

        if scope["type"] == "websocket":
            await self.app(scope, receive, send)
            return

        start = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                message.setdefault("headers", [])
                message["headers"].append((REQUEST_ID_HEADER.encode(), request_id.encode()))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            # Path only: query strings may carry WS tickets or other sensitive values.
            access_logger.info(
                "http_request",
                method=scope["method"],
                path=scope["path"],
                status=status_code,
                duration_ms=round((time.perf_counter() - start) * 1000, 1),
            )


class OriginCheckMiddleware:
    """CSRF / cross-site WebSocket hijacking defence.

    - HTTP: state-changing requests carrying an ``Origin`` outside the allowlist get a 403.
      Requests without ``Origin`` (curl, server-to-server) can't be CSRF and are allowed.
    - WebSocket: ``Origin`` is required and must be allowlisted, since browsers always send it.
    """

    def __init__(self, app: ASGIApp, allowed_origins: list[str]) -> None:
        self.app = app
        self.allowed = frozenset(allowed_origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in _SAFE_METHODS:
            origin = Headers(scope=scope).get("origin")
            if origin is not None and origin not in self.allowed:
                response = JSONResponse(
                    status_code=403, content=error_body("forbidden", "Origin not allowed.")
                )
                await response(scope, receive, send)
                return
        elif scope["type"] == "websocket":
            origin = Headers(scope=scope).get("origin")
            if origin not in self.allowed:
                access_logger.warning("websocket_origin_rejected", origin=origin)
                # Closing before accept makes the server answer the upgrade with HTTP 403.
                await send({"type": "websocket.close", "code": 1008, "reason": "origin"})
                return
        await self.app(scope, receive, send)

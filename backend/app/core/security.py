"""Password hashing, signed session tokens, persisted secret key, and WebSocket tickets."""

import os
import secrets
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from argon2 import PasswordHasher as Argon2Hasher
from argon2.exceptions import InvalidHashError, VerificationError
from itsdangerous import BadSignature, URLSafeTimedSerializer

from app.core.config import Settings

# ---------------------------------------------------------------- passwords


class PasswordHasher:
    """Argon2id with library defaults (OWASP-recommended parameters)."""

    def __init__(self) -> None:
        self._hasher = Argon2Hasher()
        # Verified against when the username doesn't exist, so response time doesn't reveal it.
        self._dummy_hash = self._hasher.hash(secrets.token_urlsafe(16))

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, password_hash: str, password: str) -> bool:
        try:
            return self._hasher.verify(password_hash, password)
        except (VerificationError, InvalidHashError):
            return False

    def burn_time(self, password: str) -> None:
        self.verify(self._dummy_hash, password)


# ---------------------------------------------------------------- secret key


def resolve_secret_key(settings: Settings) -> str:
    """Use the configured key, else load or create ``<data_dir>/.secret_key`` (mode 0600)."""
    if settings.secret_key is not None:
        key = settings.secret_key.get_secret_value()
        if len(key) < 32:
            raise ValueError("MEETMIND_SECRET_KEY must be at least 32 characters")
        return key

    path = Path(settings.data_dir) / ".secret_key"
    if path.exists():
        return path.read_text().strip()

    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_urlsafe(48)
    # O_EXCL: if two processes race, exactly one creates the file; the other re-reads it.
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return path.read_text().strip()
    with os.fdopen(fd, "w") as fh:
        fh.write(key)
    return key


# ---------------------------------------------------------------- sessions


class SessionSigner:
    """Stateless signed session token carrying the profile id.

    Trade-off: logout clears the cookie but cannot revoke a copied token before it expires.
    Acceptable for a loopback-only single-user app; revisit if MeetMind is ever exposed remotely.
    """

    _SALT = "meetmind.session.v1"

    def __init__(self, secret_key: str, max_age_seconds: int) -> None:
        self._serializer = URLSafeTimedSerializer(secret_key, salt=self._SALT)
        self._max_age = max_age_seconds

    def sign(self, profile_id: uuid.UUID) -> str:
        return self._serializer.dumps({"pid": str(profile_id)})

    def unsign(self, token: str) -> uuid.UUID | None:
        try:
            data = self._serializer.loads(token, max_age=self._max_age)
            return uuid.UUID(data["pid"])
        except (BadSignature, KeyError, TypeError, ValueError):
            return None


# ---------------------------------------------------------------- websocket tickets


@dataclass(frozen=True, slots=True)
class _Ticket:
    profile_id: uuid.UUID
    expires_at: float


class WebSocketTicketStore:
    """Short-lived, single-use tickets that authenticate WebSocket upgrades.

    A REST call (authenticated by the session cookie) issues the ticket, and the browser passes it
    in the WS URL. Tickets are kept in memory, which assumes a single backend process (true for
    local-first MeetMind).
    """

    MAX_OUTSTANDING = 1000

    def __init__(self, ttl_seconds: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl = ttl_seconds
        self._clock = clock
        self._tickets: dict[str, _Ticket] = {}

    @property
    def ttl_seconds(self) -> int:
        return self._ttl

    def issue(self, profile_id: uuid.UUID) -> str:
        self._purge_expired()
        if len(self._tickets) >= self.MAX_OUTSTANDING:
            # Drop the oldest ticket (dicts preserve insertion order).
            self._tickets.pop(next(iter(self._tickets)))
        ticket = secrets.token_urlsafe(32)
        self._tickets[ticket] = _Ticket(profile_id, self._clock() + self._ttl)
        return ticket

    def consume(self, ticket: str) -> uuid.UUID | None:
        entry = self._tickets.pop(ticket, None)
        if entry is None or entry.expires_at < self._clock():
            return None
        return entry.profile_id

    def _purge_expired(self) -> None:
        now = self._clock()
        for key in [k for k, v in self._tickets.items() if v.expires_at < now]:
            del self._tickets[key]

import stat
import time
import uuid
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.core.security import (
    PasswordHasher,
    SessionSigner,
    WebSocketTicketStore,
    resolve_secret_key,
)

SECRET = "s" * 40


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


# ---------------------------------------------------------------- passwords


def test_password_hash_round_trip() -> None:
    hasher = PasswordHasher()
    hashed = hasher.hash("correct horse battery")
    assert hashed.startswith("$argon2id$")
    assert hasher.verify(hashed, "correct horse battery")
    assert not hasher.verify(hashed, "wrong password!!")


def test_password_verify_tolerates_garbage_hash() -> None:
    assert PasswordHasher().verify("not-a-hash", "whatever") is False


# ---------------------------------------------------------------- sessions


def test_session_round_trip() -> None:
    signer = SessionSigner(SECRET, max_age_seconds=60)
    pid = uuid.uuid4()
    assert signer.unsign(signer.sign(pid)) == pid


def test_session_rejects_tampering_and_wrong_key() -> None:
    signer = SessionSigner(SECRET, max_age_seconds=60)
    token = signer.sign(uuid.uuid4())
    assert signer.unsign(token[:-2] + "xx") is None
    assert signer.unsign("garbage") is None
    assert SessionSigner("k" * 40, max_age_seconds=60).unsign(token) is None


def test_session_expires(monkeypatch: pytest.MonkeyPatch) -> None:
    signer = SessionSigner(SECRET, max_age_seconds=60)
    real_time = time.time
    token = signer.sign(uuid.uuid4())
    monkeypatch.setattr("itsdangerous.timed.time.time", lambda: real_time() + 120)
    assert signer.unsign(token) is None


# ---------------------------------------------------------------- ws tickets


def test_ticket_is_single_use() -> None:
    store = WebSocketTicketStore(ttl_seconds=30)
    pid = uuid.uuid4()
    ticket = store.issue(pid)
    assert store.consume(ticket) == pid
    assert store.consume(ticket) is None


def test_ticket_expires() -> None:
    clock = FakeClock()
    store = WebSocketTicketStore(ttl_seconds=30, clock=clock)
    ticket = store.issue(uuid.uuid4())
    clock.now += 31
    assert store.consume(ticket) is None


def test_unknown_ticket_rejected() -> None:
    assert WebSocketTicketStore(ttl_seconds=30).consume("nope") is None


def test_ticket_store_is_bounded() -> None:
    store = WebSocketTicketStore(ttl_seconds=30)
    first = store.issue(uuid.uuid4())
    for _ in range(WebSocketTicketStore.MAX_OUTSTANDING):
        store.issue(uuid.uuid4())
    assert store.consume(first) is None  # oldest evicted


# ---------------------------------------------------------------- secret key


def test_secret_key_generated_once_with_private_permissions(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, secret_key=None)
    key = resolve_secret_key(settings)
    path = tmp_path / ".secret_key"
    assert len(key) >= 32
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert resolve_secret_key(settings) == key  # reused, not regenerated


def test_configured_secret_key_wins(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, secret_key=SecretStr(SECRET))
    assert resolve_secret_key(settings) == SECRET
    assert not (tmp_path / ".secret_key").exists()


def test_short_configured_secret_key_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="at least 32"):
        resolve_secret_key(Settings(data_dir=tmp_path, secret_key=SecretStr("short")))


# ---------------------------------------------------------------- settings


def test_settings_parse_csv_lists_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MEETMIND_ALLOWED_ORIGINS", "http://a.test:3000/, http://b.test")
    monkeypatch.setenv("MEETMIND_ALLOWED_HOSTS", "a.test,b.test")
    settings = Settings()
    assert settings.allowed_origins == ["http://a.test:3000", "http://b.test"]
    assert settings.allowed_hosts == ["a.test", "b.test"]


def test_settings_reject_wildcard_origin() -> None:
    with pytest.raises(ValidationError):
        Settings(allowed_origins=["*"])

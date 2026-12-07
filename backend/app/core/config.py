"""Application settings, loaded from environment variables (prefix ``MEETMIND_``) or ``.env``."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MEETMIND_", env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"

    # --- Database ---
    database_url: str = "postgresql+asyncpg://meetmind:meetmind@127.0.0.1:5433/meetmind"
    database_echo: bool = False

    # --- Local storage ---
    data_dir: Path = Path("./data")

    # --- Logging ---
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = False  # human-readable console in dev; JSON lines when True

    # --- HTTP security ---
    # Host header allowlist (DNS-rebinding defence). Comma-separated in env.
    allowed_hosts: Annotated[list[str], NoDecode] = ["localhost", "127.0.0.1"]
    # Browser origins allowed for CORS, unsafe HTTP methods and WebSocket upgrades.
    allowed_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # Cap on request bodies (bytes). File uploads get their own limit.
    max_request_body_bytes: int = Field(default=1_000_000, gt=0)

    # --- Documents & RAG ---
    max_upload_bytes: int = Field(default=20_000_000, gt=0)
    rag_chunk_size: int = Field(default=1_200, ge=200, le=8_000)  # characters
    rag_chunk_overlap: int = Field(default=200, ge=0, le=2_000)
    rag_top_k: int = Field(default=6, ge=1, le=20)

    # --- Embeddings ---
    # "gemini" for real use. "hash" is a deterministic, offline, lexical-only embedder for tests and
    # keyless local dev. It is NOT semantic.
    embedding_provider: Literal["gemini", "hash"] = "gemini"
    embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = Field(default=768, ge=64, le=3072)
    gemini_api_key: SecretStr | None = None

    # --- Speech-to-text ---
    # "gemini": utterance transcription with a Gemini model. "fake": deterministic placeholder
    # text, for tests/e2e and keyless local runs.
    stt_provider: Literal["gemini", "fake"] = "gemini"
    # Fake STT only: cycle through these lines instead of describing the audio (e2e scripting).
    # Separate lines with "|" in the environment variable.
    stt_fake_script: Annotated[list[str], NoDecode] = []
    stt_model: str = "gemini-3.5-flash"
    stt_partials: bool = True  # re-transcribe in-progress speech for live partial captions
    # How often in-progress speech is re-transcribed for its live caption ("balanced" speed;
    # the user's answer-speed setting moves it, see app/copilot/tuning.py).
    stt_partial_interval_ms: int = Field(default=1_500, ge=500, le=10_000)
    stt_silence_ms: int = Field(default=700, ge=200, le=3_000)  # pause that ends an utterance
    # Start transcribing after this much silence; used as the final if the speaker stays quiet.
    # Saves (stt_silence_ms - stt_pause_ms) per turn. 0 turns it off.
    stt_pause_ms: int = Field(default=300, ge=0, le=3_000)
    stt_max_utterance_ms: int = Field(default=15_000, ge=3_000, le=60_000)

    # --- Answer copilot (LLM) ---
    # "gemini" for real use. "fake": deterministic rule-based detection and templated answers built
    # from the retrieved evidence, for tests/e2e and keyless local runs.
    llm_provider: Literal["gemini", "fake"] = "gemini"
    llm_model: str = "gemini-3.5-flash"
    # Wait this long after the interviewer stops for more words, unless the turn already reads
    # like a complete question. This is the "balanced" answer speed; the user's setting moves it.
    copilot_turn_gap_ms: int = Field(default=900, ge=0, le=10_000)
    # Start writing the answer while detection is still deciding, for turns that read like a
    # question; shown only once detection agrees. Costs a discarded generation when it doesn't.
    copilot_speculate: bool = True
    # How similar (cosine, question embeddings) a live question must be to a prepared one for
    # its answer to be served instead of generating one. Too low serves answers to a different
    # question; logs carry the best score of every lookup ("prepared_lookup") to tune it.
    copilot_prepared_min_score: float = Field(default=0.87, ge=0.5, le=1.0)

    # --- Sessions & auth ---
    # Signing key for session cookies. If unset, a random key is generated once and persisted
    # to ``<data_dir>/.secret_key`` (mode 0600) so sessions survive restarts.
    secret_key: SecretStr | None = None
    session_cookie_name: str = "meetmind_session"
    session_max_age_seconds: int = Field(default=12 * 3600, gt=0)
    # Secure cookies require HTTPS; plain-HTTP localhost dev must leave this False.
    session_cookie_secure: bool = False
    ws_ticket_ttl_seconds: int = Field(default=30, gt=0, le=300)

    @field_validator("stt_fake_script", mode="before")
    @classmethod
    def _split_lines(cls, value: object) -> object:
        if isinstance(value, str):
            return [line.strip() for line in value.split("|") if line.strip()]
        return value

    @field_validator("allowed_hosts", "allowed_origins", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("allowed_origins")
    @classmethod
    def _no_wildcard_origin(cls, value: list[str]) -> list[str]:
        if "*" in value:
            raise ValueError("wildcard origin is not allowed with credentialed requests")
        return [origin.rstrip("/") for origin in value]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()

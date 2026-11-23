"""Application settings, loaded from environment variables (prefix ``MEETMIND_``) or ``.env``."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MEETMIND_", env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+asyncpg://meetmind:meetmind@127.0.0.1:5433/meetmind"
    database_echo: bool = False
    data_dir: Path = Path("./data")


@lru_cache
def get_settings() -> Settings:
    return Settings()

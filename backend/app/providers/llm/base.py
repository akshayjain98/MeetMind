from collections.abc import AsyncIterator
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """The model call failed. The message is safe to show to users."""


class LLMProvider(Protocol):
    @property
    def model_id(self) -> str: ...

    async def generate_json(self, *, system: str, prompt: str, schema: type[T]) -> T:
        """One structured response, validated against ``schema``."""
        ...

    def stream_text(self, *, system: str, prompt: str) -> AsyncIterator[str]:
        """Stream a text response as it is generated."""
        ...

    async def warm_up(self) -> None:
        """Open a connection ahead of the first real request. Best effort: never raises."""
        ...

"""Reusable constrained field types.

Everything here ends up in LLM prompts eventually, so lengths and list sizes are capped. That
bounds prompt size and cost and keeps payloads sane.
"""

from typing import Annotated, Any

from pydantic import BeforeValidator, StringConstraints


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _strip(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
MediumText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2_000)
]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]

# Optional variants: blank strings become null, so the UI can just send "".
OptionalShortText = Annotated[ShortText | None, BeforeValidator(_blank_to_none)]
OptionalMediumText = Annotated[MediumText | None, BeforeValidator(_blank_to_none)]
OptionalLongText = Annotated[LongText | None, BeforeValidator(_blank_to_none)]

YearMonth = Annotated[
    str, BeforeValidator(_strip), StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
]
OptionalYearMonth = Annotated[YearMonth | None, BeforeValidator(_blank_to_none)]


def dedupe_casefold(values: list[str]) -> list[str]:
    """Drop case-insensitive duplicates, keeping the first spelling and the original order."""
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            out.append(value)
    return out

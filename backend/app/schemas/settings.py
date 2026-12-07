"""The user's copilot settings (the Settings page)."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

AnswerSpeed = Literal["fastest", "balanced", "careful"]
AnswerStyle = Literal["script", "points"]
MiniTextSize = Literal["normal", "large", "huge"]

DEFAULT_ANSWER_STYLE: AnswerStyle = "script"


class CopilotSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # fastest: answer as soon as the interviewer pauses, start writing for every substantive
    # turn, refresh live captions every second. careful: wait longer for the interviewer to
    # finish, fewer wasted answers. balanced sits between (the server's configured defaults).
    answer_speed: AnswerSpeed = "balanced"
    # script: sentences to read out loud word for word. points: an opening line + bullet points.
    answer_style: AnswerStyle = DEFAULT_ANSWER_STYLE
    # Text size of the answer in the pop-out mini window.
    mini_text_size: MiniTextSize = "large"
    # Show the interviewer's words live in the mini window, as they are spoken.
    show_live_words: bool = True


class CopilotSettingsUpdate(BaseModel):
    """Only the settings to change. Each change is saved on its own, so two quick changes made
    on the Settings page can't undo each other."""

    model_config = ConfigDict(extra="forbid")

    answer_speed: AnswerSpeed | None = None
    answer_style: AnswerStyle | None = None
    mini_text_size: MiniTextSize | None = None
    show_live_words: bool | None = None

    @model_validator(mode="after")
    def _no_nulls(self) -> "CopilotSettingsUpdate":
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Settings can't be null.")
        return self


def load_settings(raw: dict[str, Any] | None) -> CopilotSettings:
    """Stored settings, tolerating values from an older version: anything invalid is dropped
    and takes its default rather than breaking a meeting."""
    raw = dict(raw or {})
    try:
        return CopilotSettings.model_validate(raw)
    except ValidationError as exc:
        bad = {str(err["loc"][0]) for err in exc.errors() if err["loc"]}
        return CopilotSettings.model_validate({k: v for k, v in raw.items() if k not in bad})

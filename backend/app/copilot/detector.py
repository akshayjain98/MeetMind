from app.copilot.context import CopilotContext
from app.copilot.prompts import DETECTION_SYSTEM, Detection, Line, detection_prompt
from app.copilot.text import is_backchannel, looks_like_question
from app.core.logging import get_logger
from app.providers.llm import LLMError, LLMProvider

logger = get_logger(__name__)

# Categories that deserve a suggested answer. Logistics and small talk don't.
ANSWERABLE = {"project", "experience", "technical", "behavioral", "other"}


def should_answer(detection: Detection | None) -> bool:
    return bool(detection and detection.is_question and detection.category in ANSWERABLE)


class QuestionDetector:
    """Two stages: a free local filter for backchannels ("okay", "great"), then the LLM, which
    understands intent and rewrites follow-ups into standalone questions."""

    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    async def detect(
        self, context: CopilotContext, history: list[Line], turn: str
    ) -> Detection | None:
        if not turn.strip() or is_backchannel(turn):
            return None
        try:
            return await self._llm.generate_json(
                system=DETECTION_SYSTEM,
                prompt=detection_prompt(context, history, turn),
                schema=Detection,
            )
        except LLMError as exc:
            # Degrade gracefully: obvious questions still get answered without the classifier.
            logger.warning("question_detection_failed", reason=str(exc))
            if looks_like_question(turn):
                return Detection(
                    is_question=True,
                    category="other",
                    standalone_question=turn,
                    is_follow_up=False,
                )
            return None

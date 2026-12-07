"""What the "answer speed" setting changes during a meeting.

"balanced" is the server's configured behaviour (MEETMIND_COPILOT_TURN_GAP_MS,
MEETMIND_STT_PARTIAL_INTERVAL_MS). The other two move away from it, so an operator's tuning still
applies at either end.
"""

from dataclasses import dataclass

from app.schemas.settings import AnswerSpeed

# Fastest: answer once the interviewer has paused this long. Transcribing their last words takes
# longer than this anyway, so in practice it only adds a wait when they kept talking.
FASTEST_TURN_GAP_MS = 400
FASTEST_PARTIAL_INTERVAL_MS = 1_000
CAREFUL_TURN_GAP_MS = 2_000
CAREFUL_PARTIAL_INTERVAL_MS = 2_000


@dataclass(frozen=True)
class SpeedTuning:
    # How long to wait after the interviewer stops for more words, when the turn doesn't already
    # read like a complete question.
    turn_gap_ms: int
    # Start writing the answer during detection for every substantive turn, not only turns that
    # read like a question. Saves the detection round trip more often, wastes more generations.
    speculate_all: bool


def copilot_tuning(speed: AnswerSpeed, base_turn_gap_ms: int) -> SpeedTuning:
    if speed == "fastest":
        return SpeedTuning(min(base_turn_gap_ms, FASTEST_TURN_GAP_MS), speculate_all=True)
    if speed == "careful":
        return SpeedTuning(max(base_turn_gap_ms, CAREFUL_TURN_GAP_MS), speculate_all=False)
    return SpeedTuning(base_turn_gap_ms, speculate_all=False)


def partial_interval_ms(speed: AnswerSpeed, base_ms: int) -> int:
    """How often the live caption of in-progress speech is refreshed."""
    if speed == "fastest":
        return min(base_ms, FASTEST_PARTIAL_INTERVAL_MS)
    if speed == "careful":
        return max(base_ms, CAREFUL_PARTIAL_INTERVAL_MS)
    return base_ms

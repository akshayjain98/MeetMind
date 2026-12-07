"""Cheap text heuristics: question-likeness, backchannels, normalization, duplicate similarity."""

import hashlib
import re

_WORD = re.compile(r"[a-z0-9']+")

QUESTION_STARTERS = {
    "what", "why", "how", "when", "where", "which", "who", "whose", "whom",
    "can", "could", "would", "will", "do", "does", "did", "is", "are", "was", "were",
    "have", "has", "had", "should", "shall", "may", "might",
}  # fmt: skip
PROMPT_PHRASES = (
    "tell me", "walk me through", "explain", "describe", "talk about", "talk me through",
    "give me an example", "give an example", "what about", "how about", "elaborate",
    "go into", "share", "take me through", "help me understand", "curious",
    "hear about", "know about", "know more", "learn about", "understand how", "dive into",
    "let's talk", "let's discuss", "let's go", "i'd like to", "i would like to", "i want to know",
    "i'd love to", "can you", "could you", "would you", "do you", "have you", "did you",
    "what's", "how's", "why's", "where's", "who's", "what was", "how did", "why did",
)  # fmt: skip
BACKCHANNELS = {
    "ok", "okay", "great", "right", "sure", "thanks", "thank you", "mm hmm", "mhm", "yeah",
    "yes", "no", "cool", "got it", "perfect", "alright", "all right", "nice", "i see",
    "interesting", "makes sense", "awesome", "good", "very good", "understood", "hmm",
}  # fmt: skip
FILLERS = {"um", "uh", "so", "okay", "ok", "well", "like", "basically", "actually", "and", "right"}
STOPWORDS = {
    "the", "a", "an", "you", "your", "me", "i", "to", "of", "in", "on", "for", "and", "or",
    "it", "that", "this", "is", "are", "was", "were", "do", "did", "does", "can", "could",
    "would", "about",
}  # fmt: skip


def words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def normalize_question(text: str) -> str:
    tokens = words(text)
    while tokens and tokens[0] in FILLERS:
        tokens.pop(0)
    return " ".join(tokens)


def question_hash(text: str) -> str:
    return hashlib.sha256(normalize_question(text).encode()).hexdigest()


def is_backchannel(text: str) -> bool:
    normalized = " ".join(words(text))
    return normalized in BACKCHANNELS or (len(normalized.split()) <= 2 and "?" not in text)


def looks_like_question(text: str) -> bool:
    if "?" in text:
        return True
    tokens = words(text)
    while tokens and tokens[0] in FILLERS:
        tokens.pop(0)
    if not tokens:
        return False
    # "what's your role" → "what"; contractions start questions too.
    first = tokens[0].split("'", 1)[0]
    if first in QUESTION_STARTERS and len(tokens) >= 3:
        return True
    lowered = " ".join(tokens)
    return any(phrase in lowered for phrase in PROMPT_PHRASES)


def similarity(a: str, b: str) -> float:
    """Jaccard overlap of content words; 1.0 means the same question."""
    sa = {w for w in words(a) if w not in STOPWORDS}
    sb = {w for w in words(b) if w not in STOPWORDS}
    if not sa or not sb:
        return 1.0 if normalize_question(a) == normalize_question(b) else 0.0
    return len(sa & sb) / len(sa | sb)


TECHNICAL_CUES = ("design a", "design the", "how would you", "scale", "architect", "trade off")
BEHAVIORAL_CUES = ("tell me about a time", "a time when", "a time you", "example of a time")


def guess_category(text: str) -> str | None:
    """A cheap guess at detection's category, for the cases that change the answer's outline.
    None means "no outline", which covers most questions."""
    lowered = " ".join(words(text))
    if any(cue in lowered for cue in BEHAVIORAL_CUES):
        return "behavioral"
    if any(cue in lowered for cue in TECHNICAL_CUES):
        return "technical"
    return None

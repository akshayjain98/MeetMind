"""Deterministic stand-in LLM for tests, e2e and keyless local runs.

Detection: heuristics on the <turn>. Interview prep: templated questions from the project's name,
features and challenges. Answers: a templated first-person answer quoting the top
evidence (or the project overview), plus the metadata trailer. It exercises the real pipeline;
it is not a model.
"""

import asyncio
import json
import re
from collections.abc import AsyncIterator
from typing import TypeVar

from pydantic import BaseModel

from app.copilot.prompts import META_DELIMITER, Detection, QuestionSuggestions
from app.copilot.text import is_backchannel, looks_like_question

T = TypeVar("T", bound=BaseModel)


def _tag(prompt: str, name: str) -> str:
    match = re.search(rf"<{name}>(.*?)</{name}>", prompt, re.DOTALL)
    return match.group(1).strip() if match else ""


def _first_sentence(text: str) -> str:
    return text.split(". ")[0].rstrip(".")


def _suggest_questions(prompt: str) -> list[str]:
    project = _tag(prompt, "project")
    name_match = re.search(r"^Name: (.+)$", project, re.MULTILINE)
    name = name_match.group(1).strip() if name_match else "this project"
    questions = [
        f"Can you give me an overview of {name}?",
        f"What was your role on {name}?",
        f"What was the hardest challenge on {name}?",
    ]
    questions += [
        f"How did you build {f}?" for f in re.findall(r"^Feature: ([^—\n]+)", project, re.M)
    ]
    questions += [
        f"How did you handle {c}?" for c in re.findall(r"^Challenge: ([^;\n]+)", project, re.M)
    ]
    count = int(_tag(prompt, "count") or 10)
    return [q.replace(" ?", "?") for q in questions][:count]


class FakeLLM:
    def __init__(self, *, delay_s: float = 0.0) -> None:
        self._delay = delay_s
        self.json_calls: list[str] = []
        self.stream_calls: list[str] = []
        self.stream_systems: list[str] = []

    @property
    def model_id(self) -> str:
        return "fake:v1"

    async def warm_up(self) -> None:
        return None

    async def generate_json(self, *, system: str, prompt: str, schema: type[T]) -> T:
        self.json_calls.append(prompt)
        if schema is QuestionSuggestions:
            return schema.model_validate({"questions": _suggest_questions(prompt)})
        if schema is not Detection:
            raise NotImplementedError(schema)
        turn = _tag(prompt, "turn")
        question = looks_like_question(turn) and not is_backchannel(turn)
        lowered = turn.lower()
        if any(w in lowered for w in ("hear me", "schedule", "next step")):
            category = "logistics"
        elif any(w in lowered for w in ("design a", "how would you", "scale")):
            category = "technical"
        elif "tell me about a time" in lowered:
            category = "behavioral"
        else:
            category = "project"
        follow_up = lowered.startswith(("why", "and ", "what about", "how about"))
        return schema.model_validate(
            {
                "is_question": question,
                "category": category,
                "standalone_question": turn if question else "",
                "is_follow_up": follow_up and question,
            }
        )

    async def stream_text(self, *, system: str, prompt: str) -> AsyncIterator[str]:
        self.stream_calls.append(prompt)
        self.stream_systems.append(system)
        # Evidence entries can span several lines; each runs until the next "[E<n>] (" marker.
        evidence = re.findall(
            r"^\[(E\d+)\] \(([^)]*)\) (.+?)(?=^\[E\d+\] \(|\Z)",
            _tag(prompt, "evidence"),
            re.MULTILINE | re.DOTALL,
        )
        overview = re.search(r"^Overview: (.+)$", _tag(prompt, "project"), re.MULTILINE)
        if evidence:
            label, _source, text = evidence[0]
            text = re.sub(r"\s+", " ", text).strip()
            text = re.sub(r"^[A-Z][\w ]{0,30}:\s*", "", text)  # drop "Overview:"-style labels
            answer = f"In that project, {_first_sentence(text)}."
            meta = {"missing_information": [], "evidence": [label]}
        elif overview:
            answer = f"Sure. {_first_sentence(overview.group(1))}."
            meta = {"missing_information": [], "evidence": []}
        else:
            answer = "I'd need to check the specifics before answering that precisely."
            meta = {
                "missing_information": ["Project details relevant to this question"],
                "evidence": [],
            }
        full = f"{answer}\n{META_DELIMITER}\n{json.dumps(meta)}"
        for i in range(0, len(full), 12):  # small chunks, like a real stream
            if self._delay:
                await asyncio.sleep(self._delay)
            yield full[i : i + 12]

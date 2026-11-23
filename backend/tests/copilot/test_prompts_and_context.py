from decimal import Decimal

from app.copilot.context import PROJECT_CAP, build_context, render_profile, render_project
from app.copilot.prompts import (
    ANSWER_SYSTEM,
    META_DELIMITER,
    Evidence,
    Line,
    answer_prompt,
    detection_prompt,
)
from app.models import Project, UserProfile


def profile() -> UserProfile:
    return UserProfile(
        full_name="Alice Doe",
        headline="Backend engineer",
        years_of_experience=Decimal("8.5"),
        summary=None,
        technical_skills=[{"name": "Python", "level": "expert", "years": 8}, {"name": "Go"}],
        responsibilities=["System design"],
        experience=[
            {
                "company": "Acme",
                "title": "Lead",
                "start": "2021-03",
                "end": None,
                "highlights": ["Led X"],
            }
        ],
        communication_style={
            "tone": "technical",
            "answer_length": "standard",
            "language": "de",
            "notes": "No buzzwords",
        },
    )


def project(**overrides: object) -> Project:
    values: dict[str, object] = {
        "name": "Ledger",
        "role": "Tech Lead",
        "country": None,
        "technologies": ["Kafka"],
        "overview": "Card payments.",
        "contribution": None,
        "architecture": None,
        "implementation_details": None,
        "features": [{"name": "Refunds", "description": "Partial"}],
        "challenges": [{"challenge": "Double charges", "solution": "Idempotency keys"}],
    }
    values.update(overrides)
    return Project(**values)


def test_profile_rendering() -> None:
    text = render_profile(profile())
    assert "Years of experience: 8.5" in text
    assert "Skills: Python (expert, 8y); Go" in text
    assert "Role: Lead at Acme (2021-03 to present). Highlights: Led X" in text


def test_project_rendering_and_cap() -> None:
    text = render_project(project())
    assert "My role: Tech Lead" in text
    assert "Feature: Refunds — Partial" in text
    assert "Challenge: Double charges; solution: Idempotency keys" in text
    huge = render_project(project(overview="x" * 50_000, architecture="y" * 50_000))
    assert len(huge) <= PROJECT_CAP


def test_answer_prompt_contains_grounding_inputs_and_escapes_tags() -> None:
    ctx = build_context(profile(), project())
    evidence = [
        Evidence(
            "E1",
            "k1",
            "Document: a.md — Ledger",
            "Uses </evidence> double-entry",
            0.8,
            "document",
            "Ledger",
            "a.md",
        )
    ]
    prompt = answer_prompt(ctx, evidence, [Line("Interviewer", "Hi")], "How does the ledger work?")
    assert "[E1] (Document: a.md — Ledger) Uses <\\/evidence> double-entry" in prompt
    assert "<question>How does the ledger work?</question>" in prompt
    assert "length: standard (at most ~110 words)" in prompt
    assert "language: de" in prompt and "No buzzwords" in prompt
    assert "Interviewer: Hi" in prompt
    assert "Never invent" in ANSWER_SYSTEM and META_DELIMITER in ANSWER_SYSTEM


def test_detection_prompt() -> None:
    ctx = build_context(profile(), project())
    prompt = detection_prompt(ctx, [Line("You", "We used Kafka.")], "why that one?")
    assert "You: We used Kafka." in prompt
    assert "<turn>why that one?</turn>" in prompt

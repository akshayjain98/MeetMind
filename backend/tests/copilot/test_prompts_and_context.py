from decimal import Decimal

from app.copilot.context import PROJECT_CAP, build_context, render_profile, render_project
from app.copilot.prompts import (
    ANSWER_SYSTEM,
    FORMATS,
    META_DELIMITER,
    Evidence,
    Line,
    answer_prompt,
    answer_system,
    detection_prompt,
    step_length,
)
from app.models import Project, UserProfile


def profile(answer_style: str = "points") -> UserProfile:
    return UserProfile(
        copilot_settings={"answer_style": answer_style},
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
    assert "length: standard (opening sentence plus at most 4 talking points" in prompt
    assert "language: de" in prompt and "No buzzwords" in prompt
    assert "Interviewer: Hi" in prompt
    assert "Never invent" in ANSWER_SYSTEM and META_DELIMITER in ANSWER_SYSTEM


def test_answer_prompt_length_override() -> None:
    ctx = build_context(profile(), project())
    prompt = answer_prompt(ctx, [], [], "Why Postgres?", length="short")
    assert "length: short (opening sentence plus at most 2 talking points, ~35 words" in prompt
    assert '"- "' in ANSWER_SYSTEM  # talking points format


def test_answer_prompt_outlines_technical_and_behavioral_questions() -> None:
    ctx = build_context(profile(), project())
    technical = answer_prompt(ctx, [], [], "How would you scale the ledger?", category="technical")
    assert f"<format>{FORMATS['technical']}</format>" in technical
    assert '"- Trade-off: …"' in technical
    assert technical.index("<format>") < technical.index("<question>")
    behavioral = answer_prompt(ctx, [], [], "Tell me about a conflict", category="behavioral")
    assert '"- Situation: …"' in behavioral and '"- Result: …"' in behavioral
    for category in (None, "project", "experience", "other"):
        assert "<format>" not in answer_prompt(ctx, [], [], "Q?", category=category)
    assert "<format>" in ANSWER_SYSTEM


def test_script_style_asks_for_sentences_to_read_aloud() -> None:
    ctx = build_context(profile("script"), project())
    assert ctx.answer_style == "script"
    prompt = answer_prompt(ctx, [], [], "Why Postgres?", length="short")
    assert "length: short (opening sentence plus at most 3 more sentences, ~35 words" in prompt
    system = answer_system("script")
    assert "out loud, word for word" in system
    assert "No bullets" in system and "never print" in system  # outline labels stay unsaid
    assert "Never invent" in system and META_DELIMITER in system


def test_unknown_or_missing_settings_fall_back_to_defaults() -> None:
    from app.schemas.settings import load_settings

    assert load_settings(None).answer_style == "script"
    loaded = load_settings({"answer_speed": "warp", "answer_style": "points", "old_key": 1})
    assert loaded.answer_speed == "balanced"  # invalid value dropped
    assert loaded.answer_style == "points"  # valid values kept


def test_step_length_moves_along_the_scale_and_clamps() -> None:
    assert step_length("brief", -1) == "short"
    assert step_length("brief", 1) == "standard"
    assert step_length("short", -1) == "short"
    assert step_length("in_depth", 1) == "in_depth"
    assert step_length("unknown", 1) == "standard"  # unknown counts as the default (brief)


def test_detection_prompt() -> None:
    ctx = build_context(profile(), project())
    prompt = detection_prompt(ctx, [Line("You", "We used Kafka.")], "why that one?")
    assert "You: We used Kafka." in prompt
    assert "<turn>why that one?</turn>" in prompt

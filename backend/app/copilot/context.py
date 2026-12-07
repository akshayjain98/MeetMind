"""Compact, capped renderings of the profile and project for prompts."""

from dataclasses import dataclass, field
from typing import Any

from app.models import Project, UserProfile
from app.schemas.settings import AnswerStyle, load_settings

PROFILE_CAP = 4_000
PROJECT_CAP = 8_000
FIELD_CAP = 1_500


def _clip(text: str, cap: int) -> str:
    return text if len(text) <= cap else text[: cap - 1].rstrip() + "…"


@dataclass(frozen=True)
class CopilotContext:
    project_id: Any
    project_name: str
    profile_text: str
    project_text: str
    style: dict[str, Any] = field(default_factory=dict)
    # "script": sentences to read aloud as they are; "points": an opener plus talking points.
    answer_style: AnswerStyle = "script"

    @property
    def language(self) -> str:
        return str(self.style.get("language") or "en")


def render_profile(profile: UserProfile) -> str:
    lines = [f"Name: {profile.full_name}"]
    if profile.headline:
        lines.append(f"Headline: {profile.headline}")
    if profile.years_of_experience is not None:
        lines.append(f"Years of experience: {float(profile.years_of_experience):g}")
    if profile.summary:
        lines.append(f"Summary: {_clip(profile.summary, FIELD_CAP)}")
    if profile.technical_skills:
        skills = []
        for s in profile.technical_skills:
            extra = ", ".join(
                x for x in (s.get("level"), f"{s['years']:g}y" if s.get("years") else None) if x
            )
            skills.append(f"{s.get('name')} ({extra})" if extra else str(s.get("name")))
        lines.append("Skills: " + "; ".join(skills))
    if profile.responsibilities:
        lines.append("Typical responsibilities: " + "; ".join(profile.responsibilities))
    for role in profile.experience[:8]:
        period = f"{role.get('start') or '?'} to {role.get('end') or 'present'}"
        line = f"Role: {role.get('title')} at {role.get('company')} ({period})"
        highlights = role.get("highlights") or []
        if highlights:
            line += ". Highlights: " + "; ".join(highlights)
        lines.append(line)
    return _clip("\n".join(lines), PROFILE_CAP)


def render_project(project: Project) -> str:
    lines = [f"Name: {project.name}"]
    for label, value in (("My role", project.role), ("Country", project.country)):
        if value:
            lines.append(f"{label}: {value}")
    if project.technologies:
        lines.append("Technologies: " + ", ".join(project.technologies))
    for label, value in (
        ("Overview", project.overview),
        ("My contribution", project.contribution),
        ("Architecture", project.architecture),
        ("Implementation details", project.implementation_details),
    ):
        if value:
            lines.append(f"{label}: {_clip(value, FIELD_CAP)}")
    for f in project.features[:15]:
        lines.append(
            f"Feature: {f.get('name')}" + (f" — {f['description']}" if f.get("description") else "")
        )
    for c in project.challenges[:10]:
        parts = [f"Challenge: {c.get('challenge')}"]
        if c.get("solution"):
            parts.append(f"solution: {c['solution']}")
        if c.get("outcome"):
            parts.append(f"outcome: {c['outcome']}")
        lines.append("; ".join(parts))
    return _clip("\n".join(lines), PROJECT_CAP)


def build_context(profile: UserProfile, project: Project) -> CopilotContext:
    return CopilotContext(
        project_id=project.id,
        project_name=project.name,
        profile_text=render_profile(profile),
        project_text=render_project(project),
        style=dict(profile.communication_style or {}),
        answer_style=load_settings(profile.copilot_settings).answer_style,
    )

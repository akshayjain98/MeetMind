"""Render a project's structured fields as sections, so they are retrievable like documents.

One section per field; ``source_ref`` is the field name. Short fields (role, country,
technologies) are folded into a single "facts" section, so they come back together.
"""

from typing import Any

from app.models import Project
from app.rag.extraction import Section, normalize_text

FIELD_LABELS = {
    "facts": "Key facts",
    "overview": "Overview",
    "contribution": "Contribution",
    "architecture": "Architecture",
    "implementation_details": "Implementation details",
    "features": "Features",
    "challenges": "Challenges",
}


def render_project_sections(project: Project) -> list[Section]:
    sections: list[Section] = []

    facts = [f"Project: {project.name}."]
    if project.role:
        facts.append(f"My role: {project.role}.")
    if project.country:
        facts.append(f"Country: {project.country}.")
    if project.technologies:
        facts.append(f"Technologies: {', '.join(project.technologies)}.")
    sections.append(Section("facts", " ".join(facts)))

    for field in ("overview", "contribution", "architecture", "implementation_details"):
        value = getattr(project, field)
        if value:
            sections.append(Section(field, f"{FIELD_LABELS[field]}:\n{value}"))

    if project.features:
        lines = [_join(f.get("name"), f.get("description")) for f in project.features]
        sections.append(Section("features", "Features:\n\n" + "\n\n".join(lines)))

    if project.challenges:
        blocks = [_challenge(c) for c in project.challenges]
        sections.append(Section("challenges", "Challenges:\n\n" + "\n\n".join(blocks)))

    return [Section(s.label, normalize_text(s.text)) for s in sections]


def _join(name: Any, description: Any) -> str:
    return f"- {name}: {description}" if description else f"- {name}"


def _challenge(c: dict[str, Any]) -> str:
    parts = [f"Challenge: {c.get('challenge')}"]
    if c.get("solution"):
        parts.append(f"Solution: {c['solution']}")
    if c.get("outcome"):
        parts.append(f"Outcome: {c['outcome']}")
    return "\n".join(parts)

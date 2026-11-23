from app.models import Project
from app.rag.project_fields import render_project_sections


def test_renders_only_filled_fields_with_labels() -> None:
    project = Project(
        name="Payments",
        role="Tech Lead",
        country=None,
        technologies=["FastAPI", "Kafka"],
        overview="Card payments.",
        architecture=None,
        contribution="Built the ledger.",
        implementation_details=None,
        features=[{"name": "Refunds", "description": "Partial refunds"}, {"name": "Payouts"}],
        challenges=[{"challenge": "Double charges", "solution": "Idempotency keys"}],
    )
    sections = {s.label: s.text for s in render_project_sections(project)}
    assert set(sections) == {"facts", "overview", "contribution", "features", "challenges"}
    assert sections["facts"] == (
        "Project: Payments. My role: Tech Lead. Technologies: FastAPI, Kafka."
    )
    assert "- Refunds: Partial refunds" in sections["features"]
    assert "- Payouts" in sections["features"]
    assert "Solution: Idempotency keys" in sections["challenges"]
    assert "Outcome" not in sections["challenges"]


def test_minimal_project_still_has_facts() -> None:
    sections = render_project_sections(
        Project(name="X", technologies=[], features=[], challenges=[])
    )
    assert [(s.label, s.text) for s in sections] == [("facts", "Project: X.")]

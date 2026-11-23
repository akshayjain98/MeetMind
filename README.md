# MeetMind

AI project interview copilot: listens to a live interview, detects questions about your project,
and streams short, grounded answer suggestions.

- Architecture: [docs/architecture.md](docs/architecture.md)
- Decisions: [docs/decisions.md](docs/decisions.md)

## Prerequisites

Docker, [uv](https://docs.astral.sh/uv/), Node 20+ (frontend, from Milestone 3).

## Backend quickstart

```bash
docker compose up -d --wait          # Postgres on 127.0.0.1:5433
cd backend
cp .env.example .env
uv sync
uv run alembic upgrade head
uv run uvicorn --factory app.main:create_app --host 127.0.0.1 --port 8000 --reload
```

Then open http://127.0.0.1:8000/docs. Create the local account with `POST /api/v1/auth/register`
(or via the UI from Milestone 3).

## Checks

```bash
cd backend
uv run pytest            # unit + integration (creates/migrates the meetmind_test DB)
uv run ruff check . && uv run ruff format --check .
uv run mypy app tests
uv run alembic check     # no un-migrated model changes
```

## Creating a migration

```bash
uv run alembic revision --autogenerate -m "describe change"
# review the generated file, then:
uv run alembic upgrade head
```

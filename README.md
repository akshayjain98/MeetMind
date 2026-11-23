# MeetMind

AI project interview copilot: listens to a live interview, detects questions about your project,
and streams short, grounded answer suggestions.

- Architecture: [docs/architecture.md](docs/architecture.md)
- Decisions: [docs/decisions.md](docs/decisions.md)

## Prerequisites

Docker, [uv](https://docs.astral.sh/uv/), Node 20+ (frontend, from Milestone 3).

## Backend quickstart

```bash
docker compose up -d --wait          # Postgres + pgvector on 127.0.0.1:5433
cd backend
cp .env.example .env
uv sync
uv run alembic upgrade head
uv run uvicorn --factory app.main:create_app --host 127.0.0.1 --port 8000 --reload
```

API docs: http://127.0.0.1:8000/docs

To index documents with real embeddings, put a Gemini API key in `backend/.env`
(`MEETMIND_GEMINI_API_KEY=...`). Without one, uploads fail with a clear message (Retry once the key
is set). For keyless local experiments, `MEETMIND_EMBEDDING_PROVIDER=hash` gives offline lexical
search.

## Frontend quickstart

```bash
cd frontend
npm install
npm run dev        # http://localhost:3000, proxies /api/* to the backend on :8000
```

On first visit you'll be asked to create the local account.

Live meetings need Chrome or Edge for tab-audio capture. Open MeetMind on `http://localhost:3000`:
microphone and tab capture require a secure context, and `localhost` counts as one. Use headphones so
your microphone doesn't pick up the interviewer.

## Checks

```bash
cd backend
uv run pytest            # unit + integration (creates/migrates the meetmind_test DB)
uv run ruff check . && uv run ruff format --check .
uv run mypy app tests scripts
uv run alembic check     # no un-migrated model changes

cd ../frontend
npm run lint && npm run typecheck
npm test                 # Vitest unit + component tests
npm run test:e2e         # Playwright: prod build + real backend on a fresh meetmind_e2e DB
                         # (first time: npx playwright install chromium)
npm run api:check        # generated API types match the backend
```

After changing backend request/response models, run `npm run api:generate` in `frontend/`.

## Creating a migration

```bash
uv run alembic revision --autogenerate -m "describe change"
# review the generated file, then:
uv run alembic upgrade head
```

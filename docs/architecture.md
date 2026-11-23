# MeetMind — Architecture

AI project interview copilot. During a live interview, MeetMind listens to the meeting, detects
questions about **one selected project**, and streams short, grounded answer suggestions that the
user reads and speaks.

> Scope guard: one user profile, one selected project per meeting. No summaries, tasks, CRM,
> collaboration, or multi-project reasoning.

## 1. System overview

```mermaid
flowchart LR
  subgraph Browser["Browser (Next.js)"]
    MIC[Mic capture<br/>getUserMedia]
    TAB[Tab audio capture<br/>getDisplayMedia]
    WK[AudioWorklet<br/>PCM16 16 kHz mono]
    UI[Live copilot UI<br/>answers + transcript]
    MIC --> WK
    TAB --> WK
  end

  subgraph API["FastAPI (127.0.0.1)"]
    REST[REST routers]
    WS[Meeting WebSocket]
    SESS[Meeting session<br/>orchestrator]
    STT[STT adapter]
    QD[Question detector]
    RAG[Retriever]
    GEN[Answer generator]
    ING[Ingestion pipeline]
  end

  PG[(PostgreSQL<br/>source of truth)]
  CH[(ChromaDB<br/>derived vector index)]
  FS[(Local filesystem<br/>uploads)]
  LLM[[Gemini LLM]]
  EMB[[Gemini embeddings]]
  STTP[[STT provider]]

  WK -- binary frames --> WS
  WS -- JSON events --> UI
  UI -- REST --> REST
  WS --> SESS --> STT --> STTP
  SESS --> QD --> GEN
  GEN --> RAG --> CH
  GEN --> LLM
  QD --> LLM
  REST --> ING --> FS
  ING --> EMB --> CH
  REST --> PG
  SESS --> PG
```

## 2. Backend layout

Layered architecture. Dependencies point inward only: routers → services → repositories → models.
Providers sit behind `Protocol` interfaces and are injected, never imported directly by services.

```
backend/app/
  core/          config, logging, security (session, ws tickets), errors
  db/            declarative base, engine/session factory          ← Milestone 1
  models/        SQLAlchemy ORM entities                            ← Milestone 1
  schemas/       Pydantic request/response + WS event models
  repositories/  data access; every project-scoped query takes owner_id
  services/      business logic (profile, project, ingestion, meeting, answering)
  providers/     llm/, embeddings/, stt/  — Protocol + Gemini/other adapters
  rag/           extraction, chunking, indexing, retrieval
  realtime/      WebSocket endpoint, frame codec, per-meeting session orchestrator
  api/           FastAPI routers + dependency wiring
```

Dependency injection uses FastAPI `Depends` with factory functions in `api/deps.py`; tests override
them via `app.dependency_overrides` (e.g. fake LLM / STT providers).

## 3. Frontend layout (planned)

```
frontend/src/
  app/(routes)/profile | project | meeting/[id] | answers/[meetingId]
  components/ui/       shadcn/ui primitives
  features/            profile, project, meeting (capture, transcript, answers)
  lib/api/             typed REST client (types generated from FastAPI OpenAPI)
  lib/audio/           capture, AudioWorklet, frame encoder
  lib/ws/              typed meeting socket client with reconnect
  stores/              Zustand: meetingStore (transcript, answers, capture state)
```

No secrets reach the browser; all provider calls are server-side.

## 4. Data model

```mermaid
erDiagram
  user_profiles ||--o{ projects : owns
  projects ||--o{ project_documents : has
  projects ||--o{ project_knowledge : has
  project_documents ||--o{ project_knowledge : "chunked into"
  projects ||--o{ meetings : "selected for"
  meetings ||--o{ transcript_segments : records
  meetings ||--o{ ai_answers : produces
  transcript_segments |o--o{ ai_answers : triggers
  ai_answers |o--o{ ai_answers : "follow-up of"
```

| Table | Purpose | Notable design |
|---|---|---|
| `user_profiles` | Professional profile; also the authorization principal | experience, skills, responsibilities, communication style as JSONB |
| `projects` | The project being interviewed about | structured fields (overview, country, technologies, architecture, features, contribution, challenges, implementation details); unique `(profile_id, name)` |
| `project_documents` | Uploaded file metadata | bytes on disk at server-generated `stored_path`; unique `(project_id, sha256)` dedupes uploads; status lifecycle |
| `project_knowledge` | Retrievable chunks from documents **and** structured project fields | row id = Chroma vector id; `embedding_model` tracks re-embedding needs; CHECK ties `source_type` to `document_id` |
| `meetings` | One copilot session for one project | `settings` JSONB snapshots provider/model choices |
| `transcript_segments` | Final transcript segments | `source` (microphone/tab), `speaker_role`, `start_ms`/`end_ms` offsets, unique `(meeting_id, sequence)` |
| `ai_answers` | Generated suggestions | `question_hash` for dedupe, `evidence` + `missing_information` for grounding, latency metrics, follow-up link |

Conventions: UUID PKs (`gen_random_uuid()` server default), `timestamptz`, deterministic constraint
names, enums stored as `VARCHAR + CHECK`, every ownership FK `ON DELETE CASCADE`.

## 5. Live meeting pipeline

```mermaid
sequenceDiagram
  participant B as Browser
  participant W as Meeting WS
  participant S as STT
  participant Q as Question detector
  participant G as Answer generator
  participant DB as Postgres

  B->>W: connect (ws ticket, Origin checked)
  loop audio
    B->>W: binary frame [source|seq|PCM16]
    W->>S: forward per-source stream
    S-->>W: partial / final transcript
    W-->>B: transcript.partial / transcript.final
  end
  W->>DB: persist final segment
  W->>Q: final interviewer segment + recent context
  Q-->>W: question (standalone, follow-up?)
  W->>W: duplicate check, cancel superseded answer
  W->>G: generate(question, profile, project, retrieved evidence)
  G-->>B: answer.started / answer.delta… / answer.completed
  G->>DB: persist ai_answer
```

### WebSocket protocol (draft, finalized in the audio milestone)

`/ws/meetings/{meeting_id}?ticket=…`

- **Client → server, binary:** `[u8 source (0=mic, 1=tab)][u32 seq][PCM16LE mono 16 kHz]`, ~40–100 ms frames.
  Each source is a separate STT stream; sources are never mixed.
- **Client → server, JSON:** `start`, `source.paused` / `source.resumed`, `answer.cancel`, `end`.
- **Server → client, JSON:** `transcript.partial`, `transcript.final`, `question.detected`,
  `answer.started`, `answer.delta`, `answer.completed`, `answer.cancelled`, `answer.failed`, `error`.
  All events are Pydantic models and carry `meeting_id` and timestamps.

### Question detection

1. Only `tab` (interviewer) finals are considered; `microphone` speech is the user's.
2. End-of-turn gating: act on the final segment after a short silence, merging consecutive fragments.
3. Cheap heuristic prefilter (question words, `?`, "walk me through / tell me about / explain"),
   so ordinary statements don't trigger an LLM call.
4. LLM classifier (fast Gemini model, JSON output) returns `is_question`, a **standalone rewrite**
   using the last few turns (this is how follow-ups like "why that one?" resolve), and `is_follow_up`.

### Answer generation

- Context: compact profile + project summary (always) + top-k retrieved chunks filtered by `project_id`.
- Grounding rules in the system prompt: use only supplied facts, never invent metrics or
  achievements, and emit a `missing_information` list instead of guessing.
- Short, conversational output in the user's preferred style; streamed token-by-token.
- One active generation per meeting: a new question cancels the previous task (`asyncio` task
  cancellation propagated to the provider stream); explicit `answer.cancel` is supported.
- Duplicate suppression: normalized-question hash, plus embedding similarity against answers
  from the last few minutes.

## 6. Providers

| Concern | Interface | Default |
|---|---|---|
| LLM (detection + answers) | `LLMProvider.stream(...)`, `complete_json(...)` | Gemini API |
| Embeddings | `EmbeddingProvider.embed(texts)` | Gemini embeddings |
| Speech-to-text | `STTProvider.open_stream(source) -> partial/final events` | **To be chosen in the transcription milestone.** Candidates: Deepgram streaming (low latency), Gemini Live API input transcription, local faster-whisper (fully local, higher latency) |

Model names are configuration, not code.

## 7. Security

- Server binds to `127.0.0.1`; Postgres is exposed on loopback only.
- **Auth:** signed, httpOnly, `SameSite=Strict` session cookie for REST. The WebSocket requires a
  short-lived single-use ticket from an authenticated REST call, plus an `Origin` allowlist check
  before `accept()`.
- **Project-level authorization:** repositories resolve every project, meeting, document or answer
  through `project.profile_id == current_profile.id`. Resources outside that scope return 404.
- **Uploads:** size cap, extension *and* magic-byte allowlist (PDF, DOCX, MD, TXT), stored under
  `data/uploads/{project_id}/{uuid}`. The client filename is never used as a path. SHA-256 dedupe.
- Provider keys live only in backend env (`MEETMIND_*`). Nothing secret ships in frontend bundles.

## 8. Observability

Structured JSON logs with `request_id` and `meeting_id` context. Answer latency (`first_token_ms`,
`total_ms`) is persisted per answer for tuning.

## 9. Milestones

| # | Milestone | Status |
|---|---|---|
| 1 | Architecture & database design | ✅ done — awaiting review |
| 2 | Backend foundation (app factory, DI, logging, errors, auth, health) | |
| 3 | Frontend foundation (Next.js, Tailwind, shadcn/ui, Zustand, API client) | |
| 4 | Profile & project management (REST + screens) | |
| 5 | RAG (upload, extraction, chunking, embeddings, Chroma, retrieval) | |
| 6 | Audio capture & binary WS streaming | |
| 7 | Transcription (partial/final, timestamps, sources) | |
| 8 | Question detection & streamed answer generation | |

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

  PG[(PostgreSQL + pgvector<br/>source of truth, incl. embeddings)]
  FS[(Local filesystem<br/>uploads)]
  LLM[[Gemini LLM]]
  EMB[[Gemini embeddings]]
  STTP[[STT provider]]

  WK -- binary frames --> WS
  WS -- JSON events --> UI
  UI -- REST --> REST
  WS --> SESS --> STT --> STTP
  SESS --> QD --> GEN
  GEN --> RAG --> PG
  GEN --> LLM
  QD --> LLM
  REST --> ING --> FS
  ING --> EMB --> PG
  REST --> PG
  SESS --> PG
```

## 2. Backend layout

Layered architecture. Dependencies point inward only: routers → services → repositories → models.
Providers sit behind `Protocol` interfaces and are injected, never imported directly by services.

```
backend/app/
  main.py        app factory (create_app) + lifespan                 ← M2
  core/          config, logging, errors, middleware, security       ← M2
  db/            declarative base, engine/session factory            ← M1
  models/        SQLAlchemy ORM entities                              ← M1
  schemas/       Pydantic request/response (+ WS events later)        ← M2: auth, health, errors
  repositories/  data access; project-scoped reads take owner_id      ← M2: profile, project
  services/      business logic                                       ← M2: auth
  providers/     llm/, embeddings/, stt/  (Protocol + adapters)
  rag/           extraction, chunking, indexing, retrieval
  realtime/      WebSocket endpoint, frame codec, meeting orchestrator
  api/           routers + deps.py (DI wiring)                        ← M2
```

Dependency injection uses FastAPI `Depends` with factory functions in `api/deps.py`. App-scoped
singletons (engine, session signer, WS ticket store, password hasher) are built once in
`create_app`/lifespan and stored on `app.state`. Request-scoped objects (DB session, repositories,
services) are built per request. Tests override them via `app.dependency_overrides`.
Services commit explicitly, and the request session rolls back anything left uncommitted.

### HTTP request path

```
RequestContext (request id, access log)
  → TrustedHost (Host allowlist: DNS-rebinding defence)
    → CORS (allowlisted origins, credentials)
      → OriginCheck (CSRF / cross-site WS defence)
        → routes → services → repositories
```

Every non-2xx response uses one envelope:
`{"error": {"code", "message", "details", "request_id"}}`. Validation errors never echo submitted
values, and 500s never leak exception text.

### REST API (so far)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/v1/health` | — | liveness |
| GET | `/api/v1/health/ready` | — | readiness (DB `SELECT 1`, 2 s timeout, 503 on failure) |
| GET | `/api/v1/auth/status` | — | `{registered}`, so the UI can pick register vs. login |
| POST | `/api/v1/auth/register` | — | create the single local account (409 if one exists) |
| POST | `/api/v1/auth/login` | — | set the session cookie |
| POST | `/api/v1/auth/logout` | — | clear the session cookie |
| GET | `/api/v1/auth/me` | cookie | current profile summary |
| POST | `/api/v1/auth/ws-ticket` | cookie | single-use WS ticket (30 s) |
| GET | `/api/v1/profile` | cookie | full profile |
| PUT | `/api/v1/profile` | cookie | replace editable profile fields |
| GET | `/api/v1/projects` | cookie | list own projects (summaries) |
| POST | `/api/v1/projects` | cookie | create (409 on duplicate name) |
| GET | `/api/v1/projects/{id}` | cookie + owner | full project (404 if not yours) |
| PUT | `/api/v1/projects/{id}` | cookie + owner | replace project fields |
| DELETE | `/api/v1/projects/{id}` | cookie + owner | delete with cascade (+ files, vectors) |
| GET | `/api/v1/projects/{id}/documents` | cookie + owner | list documents with status |
| POST | `/api/v1/projects/{id}/documents` | cookie + owner | multipart upload (201; 409/413/415/422) |
| GET | `/api/v1/projects/{id}/documents/{doc}` | cookie + owner | one document |
| POST | `/api/v1/projects/{id}/documents/{doc}/reprocess` | cookie + owner | re-run ingestion (202) |
| DELETE | `/api/v1/projects/{id}/documents/{doc}` | cookie + owner | delete file, chunks, vectors |
| POST | `/api/v1/projects/{id}/search` | cookie + owner | semantic search `{query, k}` |
| GET | `/api/v1/projects/{id}/prep` | cookie + owner | prepared answers + `suggesting` flag |
| POST | `/api/v1/projects/{id}/prep/suggest` | cookie + owner | suggest likely questions `{count}` and answer them (202, background) |
| POST | `/api/v1/projects/{id}/prep/answers` | cookie + owner | add your own question (201; 409 if already listed or 100 reached) |
| PUT | `/api/v1/projects/{id}/prep/answers/{pid}` | cookie + owner | replace question + answer (blank answer → written for you) |
| POST | `/api/v1/projects/{id}/prep/answers/{pid}/regenerate` | cookie + owner | rewrite the answer (202) |
| DELETE | `/api/v1/projects/{id}/prep/answers/{pid}` | cookie + owner | delete |
| POST | `/api/v1/projects/{id}/meetings` | cookie + owner | create a meeting (`created`) |
| GET | `/api/v1/projects/{id}/meetings` | cookie + owner | list meetings, newest first |
| GET | `/api/v1/meetings/{id}` | cookie + owner | one meeting |
| POST | `/api/v1/meetings/{id}/end` | cookie + owner | end (idempotent; closes any live socket) |
| GET | `/api/v1/meetings` | cookie | all your meetings with project name, answer/segment counts |
| GET | `/api/v1/meetings/{id}/transcript` | cookie + owner | final segments, time-ordered |
| GET | `/api/v1/meetings/{id}/answers` | cookie + owner | detected questions and suggested answers |
| WS | `/api/v1/ws/meetings/{id}?ticket=` | ticket + Origin | live audio + transcript events (protocol below) |

PUT means full replacement: the forms always send the whole object, which avoids PATCH merge
rules for nested lists. Every JSONB field has a typed Pydantic sub-model (experience entry,
skill, communication style, feature, challenge), with length and count caps, because all of it
ends up in LLM prompts. Blank optional strings become `null`, technologies are de-duplicated
case-insensitively, and duplicate skills are rejected. Request bodies are capped at 1 MB by
`MaxBodySizeMiddleware` (Content-Length or streamed count → 413).

OpenAPI: `/api/v1/openapi.json` (interactive `/docs` outside production).

## 3. Frontend

Next.js 16 (App Router, Cache Components + Partial Prefetching), React 19, strict TypeScript,
Tailwind v4, shadcn/ui (Radix, Nova preset), Zustand.

```
frontend/src/
  proxy.ts                 optimistic gate: no session cookie → /login?next=…
  app/
    layout.tsx             fonts, theme, AuthStoreProvider, toaster
    login/page.tsx         register-or-login (chosen by /auth/status)
    (app)/layout.tsx       AuthGate + AppHeader: every screen below is authenticated
    (app)/page.tsx         workflow overview
    (app)/profile          profile editor
    (app)/project          project list → /project/new, /project/[projectId] editor
    (app)/meeting|answers  placeholders until M6/M8
  components/ui/           shadcn/ui primitives (generated, owned by us)
  components/app-shell/    header + nav
  features/auth/           AuthApi (interface + HTTP impl), AuthForm, AuthGate, LoginScreen
  features/profile|projects/  api.ts (interface + HTTP impl), form-model.ts (API ⇄ form mapping),
                           components (screen + react-hook-form form)
  features/documents/      DocumentsPanel (upload, status polling, retry, delete),
                           KnowledgeSearchPanel ("Test retrieval" on the project editor)
  components/forms/        FormField, FormSection, SaveBar, TagInput, server-error mapping
  hooks/                   useLoadOnce, useUnsavedChangesWarning
  lib/api/                 schema.d.ts (generated), typed client, ApiError normalization
  stores/                  Zustand stores, created per provider (never module singletons)
```

**Rendering model.** Pages are static shells; interactive parts are client components that call the
API from the browser. FastAPI owns the session, so the Next server never reads it, apart from
`proxy.ts` checking whether the cookie is present.

**Same-origin API.** Next rewrites `/api/*` to the backend (`MEETMIND_BACKEND_URL`, server-side
only). The browser only ever talks to the frontend origin, so the session cookie is first-party,
`SameSite=Strict` works, and CORS isn't involved. The WebSocket (M6) will connect to the backend
directly with a ticket, since a ticket doesn't need a cookie.

**Typed contract.** `npm run api:generate` exports FastAPI's OpenAPI schema (no server or DB
needed) and runs `openapi-typescript`. `npm run api:check` fails if the committed types are stale.

**Auth flow.**
1. `proxy.ts` redirects to `/login?next=<path>` when no session cookie is present.
2. `AuthGate` calls `/auth/me`. On 401, which covers expired or forged cookies the proxy can't
   judge, it redirects to `/login`.
3. `LoginScreen` shows registration on first run and login afterwards. After success it navigates
   to a validated `next`, which must be a same-origin path, so it can't be an open redirect.
4. Logout clears the cookie, then does a full page load so no client state survives. Cache
   Components keeps visited routes mounted as hidden `<Activity>`, so a router push would leak
   state.

**Activity rules (Cache Components keeps visited routes mounted but hidden; effects re-run on
re-show):**
- *Editable forms* load once per instance (`useLoadOnce`), so returning to a page never overwrites
  an unsaved draft. Verified end-to-end: drafts survive in-app navigation.
- *Read-only lists* refetch on every show, so they stay fresh after edits elsewhere.
- *Create forms* reset to blank after success. The hidden instance would otherwise show the
  previous project the next time "New project" opens.
- *Per-entity editors* are keyed by id (`key={projectId}`), so switching entities never reuses
  state.
- *Shell components* avoid `usePathname()` outside Suspense: on dynamic routes it's request-time
  data, and it would fail the prerender.
- *Live meeting (M6)* deliberately keeps capture alive across navigation: the controller lives in a
  store above the routes, not in the page's effects.

**Forms.** react-hook-form, with string-based form values mapped to and from the typed API shape
in `form-model.ts` (unit-tested). Client rules mirror the server's for instant feedback; server
422s are mapped back onto nested fields (`experience.0.title`), and anything unmappable is listed
in a form-level alert. A sticky save bar shows dirty state, with discard and save, and
`beforeunload` guards tab close.

**Security headers.** `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`,
`Permissions-Policy` granting only `microphone` and `display-capture` to self. No `X-Powered-By`.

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
| `project_knowledge` | Retrievable chunks from documents **and** structured project fields | `embedding` (pgvector, dimensionless) on the same row; `embedding_model` says which model made it and drives re-embedding; CHECKs tie `source_type` to `document_id` and `embedding` to `embedding_model` |
| `meetings` | One copilot session for one project | `settings` JSONB snapshots provider/model choices |
| `transcript_segments` | Final transcript segments | `source` (microphone/tab), `speaker_role`, `start_ms`/`end_ms` offsets, unique `(meeting_id, sequence)` |
| `ai_answers` | Generated suggestions | `question_hash` for dedupe, `evidence` + `missing_information` for grounding, latency metrics, follow-up link |

Conventions: UUID PKs (`gen_random_uuid()` server default), `timestamptz`, deterministic constraint
names, enums stored as `VARCHAR + CHECK`, every ownership FK `ON DELETE CASCADE`.

## 4a. Knowledge & retrieval (RAG)

```mermaid
flowchart LR
  U[Upload] --> V["Validate<br/>extension + magic bytes<br/>size cap, sha256 dedupe"]
  V --> S["Store<br/>uploads/&lt;project&gt;/&lt;uuid&gt;.ext (0600)"]
  S --> Q[(Worker queue)]
  P[Project create/update] --> Q
  Q --> X["Extract<br/>PDF pages · DOCX headings/tables<br/>Markdown headings · UTF-8 text"]
  X --> C["Chunk<br/>~1200 chars, 200 overlap<br/>paragraph → sentence → word"]
  C --> K[(project_knowledge rows)]
  K --> E[Embed<br/>Gemini, batches of 64]
  E -->|"vector on the same row"| K
  QRY[Question] --> EQ[Embed query] --> R["One SQL query: cosine distance (&lt;=&gt;)<br/>WHERE project_id + current model<br/>ORDER BY distance LIMIT k"]
  K --> R
```

- **Ingestion is asynchronous.** Upload returns 201 with `status=uploaded`. A single in-process
  worker extracts, chunks, embeds and indexes, moving the document to `ready` or to `failed` with a
  user-safe reason. The UI polls while anything is pending.
- **Upload safety.**
  - The type is decided by extension plus content check; the client Content-Type is ignored.
  - Streaming size cap (20 MB), enforced both by middleware (per-route limit) and while staging.
  - DOCX zip-bomb guard (entry count, total uncompressed size).
  - PDF page cap, an extracted-text cap, and rejection of encrypted PDFs.
  - Server-generated file names: the client filename is sanitized and used for display only.
  - Staging and the final move are atomic, with nothing left behind on rejection.
- **Project fields are knowledge too.** Facts (role, country, technologies), overview,
  contribution, architecture, implementation details, features and challenges are rendered into
  sections and chunked (`source_type=project_field`, `source_ref=<field>`). Sync is incremental:
  unchanged chunks (same hash and model) keep their vectors, and only edits are re-embedded.
- **Embeddings carry context; storage doesn't.** The embedded text is
  `"Document: design.pdf — page 3\n\n<chunk>"`, while the stored chunk is the plain text that
  answer generation will quote.
- **Retrieval** embeds the query (task type `RETRIEVAL_QUERY`) and runs one pgvector query over
  `project_knowledge`: cosine distance, filtered by `project_id` and the current
  `embedding_model`, top k. Vectors and chunks are the same row, so there are no stale or foreign
  vectors to reconcile. The search is exact (no ANN index); see D48.
- **Recovery.** At startup a queued job re-enqueues documents stuck in uploaded/processing,
  re-syncs project fields, and embeds rows with no vector for the current model. That covers
  crashes, a missing API key, and an embedding-model change (old vectors are overwritten in place).
- **Cleanup.** Deleting a document removes its file and, by cascade, its chunks and their vectors.
  Deleting a project also removes its upload directory.
- **Providers.** `EmbeddingProvider` protocol: `gemini` (default, `gemini-embedding-001`, 768
  dims, normalized, retry with backoff on 408/429/5xx) or `hash` (deterministic, offline, lexical;
  used by tests and e2e). Vectors are written in the same transaction as their chunk rows.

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

### WebSocket protocol (v1, implemented in M6: `backend/app/realtime/protocol.py`)

`/api/v1/ws/meetings/{meeting_id}?ticket=…`. The browser connects straight to the backend
(`NEXT_PUBLIC_MEETMIND_WS_URL`); the single-use ticket replaces the cookie.

- **Binary audio frames (client → server):** a 12-byte little-endian header
  `u8 version=1 | u8 source (0 mic, 1 tab) | u16 flags | u32 seq | u32 timestamp_ms`, followed by
  PCM16LE mono 16 kHz samples. Frames are 100 ms (3,200 bytes) and capped at 1 s.
  - Sequence numbers are per source; gaps and reordering are counted.
  - `timestamp_ms` uses a shared capture clock, so mic and tab line up.
  - The header layout is pinned by identical test vectors in Python and TypeScript.
- **Control (JSON):**
  - `start {sources}` must come first, within 10 s.
  - `source_state {source, state: active|muted|ended}`, `stop`, and `ping` (every 10 s).
- **Server events:**
  - `ready`, `audio_stats` (1 Hz, per source: frames, seconds, gaps, out-of-order, level dBFS,
    receiving).
  - `pong`, `error {code, message}`, and `meeting_ended`.
  - Transcription (M7):
    - `speech {source, speaker_role, speaking, utterance_id}` marks speech starting and stopping.
    - `transcript_partial {utterance_id, source, speaker_role, start_ms, text}` is the in-progress
      text.
    - `transcript_final {utterance_id, segment}` delivers a persisted segment.
    - `transcript_discard {utterance_id}` drops a partial (noise, nothing intelligible, or STT
      failure).
  - Copilot (M8):
    - `answer_started {answer}` and `answer_delta {answer_id, text}` while the answer streams.
    - `answer_completed`, `answer_cancelled` or `answer_failed {answer}` when it ends.
    - `question_duplicate {answer_id, question}` points back to an earlier answer.
- **Client control (M8):** `answer_cancel {answer_id}`; `answer_now` answers the interviewer's
  latest substantive turn even if detection skipped it (or flashes its answer if it already has
  one); `answer_redo {answer_id, length: "shorter"|"longer"}` answers the same question again one
  step along the length scale (short → brief → standard → detailed → in-depth); `ask {text}` is a
  quick lookup the user typed, answered tersely from the notes (`origin: "typed"`) alongside any
  spoken answer. Live hotkeys: `A` answer now, `Esc` stop, `S` shorter, `L` longer, `/` lookup.
- **Limits:**
  - Per-source token bucket: 2× real time sustained, 4 s burst, then close 4429.
  - 30 s idle timeout (close 4408), and 4 KB control messages.
- **Close codes:** 1000 normal · 1008 auth/origin · 4400 protocol · 4404 meeting not found (also
  someone else's meeting) · 4408 idle · 4409 replaced · 4410 meeting ended · 4429 rate limited.
- **Lifecycle:**
  - The first `start` moves the meeting `created → live` and sets `started_at`.
  - A disconnect leaves it live, so the client can reconnect.
  - `stop` (or REST `end`) moves it to `ended`; an ended meeting refuses new connections.
  - One connection per meeting: a newer one takes over (4409 to the old one).
- **Audio consumers:** `AudioConsumer.on_start / on_audio / on_source_state / on_stop`, created
  per meeting by `app.state.audio_consumer_factory`. Speech-to-text plugs in here in M7. A failing
  consumer is logged and reported as an `error` event without killing the connection.

### Browser audio capture (M6: `frontend/src/features/meeting/`)

```
getDisplayMedia (tab, interviewer) ─┐            one AudioContext per source
getUserMedia   (mic, you)          ─┴─► MediaStreamSource → AudioWorklet (mono Float32 chunks)
      → StreamingResampler (→16 kHz, box-filter anti-alias) → PCM16 → Framer (100 ms)
      → encodeAudioFrame → WebSocket
```

- **Sources stay separate end to end;** they are never mixed. The mic uses echo cancellation and
  noise suppression; tab audio uses neither. Headphones are recommended.
- **Acquisition order:** the tab first, because `getDisplayMedia` needs the click's user
  activation; then the mic; then the meeting record; then the socket. If any requested source
  fails, nothing is created and all media is released.
- **Interruptions:**
  - Permission denied, no device and device busy map to specific, actionable messages.
  - A tab shared without audio is detected and explained.
  - "Stop sharing" or an unplugged device marks the source `ended`, tells the server, and offers
    Reshare/Retry.
  - Muted tracks are reported.
  - Unexpected socket drops reconnect with backoff and a fresh ticket (max 8 tries). Frames are
    dropped and counted meanwhile.
  - Terminal close codes don't reconnect.
- **Navigation:** the `LiveMeetingController` (plain TS) lives in a Zustand store provided by the
  authenticated layout, above the routes. Capture keeps running when the user visits another
  screen, and a header indicator links back. `beforeunload` warns while live.

### Transcription (M7: `backend/app/stt/`)

```
frames ─► UtteranceSegmenter (per source, energy VAD) ─► SpeechStarted / InterimReady / UtteranceEnded
                                                        │                 │
                                     partial (≤1 in flight, latest wins)  final queue (per source, ordered)
                                                        ▼                 ▼
                                                   Transcriber.transcribe(pcm, hints)
                                                        ▼                 ▼
                                             transcript_partial   persist TranscriptSegment → transcript_final
```

- **Segmentation.**
  - A frame is speech if it's ≥ max(−50 dBFS, noise floor + 10 dB). The noise floor falls
    instantly and rises at most 2 dB/s: constant hum is absorbed, and sustained speech can't
    raise the floor to its own level.
  - Utterances include 300 ms of pre-roll and end after 700 ms of silence (keeping a 200 ms
    tail). They're force-split at 15 s with no gap.
  - Blips under 300 ms of speech are discarded.
  - Interim checkpoints come every 2 s.
  - Muting or ending a source, or closing the connection, flushes the utterance in progress.
- **Speaker** comes from the source: tab = interviewer, mic = user (decision D5).
- **Timestamps:** `start_ms`/`end_ms` come from the frames' shared capture clock, so both sources
  interleave correctly. `sequence` is per meeting, in persistence order, and continues across
  reconnects; collisions after a takeover are retried.
- **Concurrency:** each source has its own final worker, so a slow interviewer transcription
  never delays yours. Finals stay in order within a source; across sources, ordering is by
  `start_ms`.
- **Hints:** the language comes from the profile's communication style. Vocabulary is the project
  name, its technologies and the profile's skills (up to 60), so domain terms are spelled right.
- **Failures:** a failed or empty final emits `transcript_discard`. Failures are reported as a
  non-fatal `error {code: transcription_failed}`, at most every 30 s, and capture continues.
- **Provider:** `Transcriber` protocol, with two implementations.
  - `gemini` (default, `gemini-3.5-flash`): `generate_content` with inline WAV, temperature 0,
    verbatim-only instructions and thinking disabled. If a model rejects that, the request is
    retried once without it and the choice is remembered. Retries cover 408/429/5xx with a 20 s
    timeout.
  - `fake`: deterministic `[speech 1.7s]`, for tests and e2e.

### Question detection and answers (M8: `backend/app/copilot/`)

```
transcript_final (interviewer) ─► turn buffer ─┬─ reads like a question? ─► process now
                                               └─ else wait 1.5 s (cancelled while they keep talking)
process turn ─► backchannel? ─► drop
            ─► LLM detection (JSON: is_question, category, standalone rewrite, is_follow_up)
            ─► logistics/small talk? ─► drop
            ─► duplicate of a recent answer? ─► question_duplicate (flash the earlier answer)
            ─► cancel any answer in progress ─► AIAnswer(streaming) ─► answer_started
            ─► retrieve top-k evidence (pgvector, this project) ─► prompt
            ─► stream ─► MetaSplitter ─► answer_delta… ─► answer_completed (+ missing info, sources)
```

- **Copilot** (one per meeting connection) is an `AudioConsumer` and the transcription consumer's
  `TranscriptListener`: it gets speech start/stop and final segments, and handles `answer_cancel`, `answer_now`, `answer_redo` and `ask`.
  - It reloads recent conversation and answers on reconnect, for context and de-duplication.
  - Candidate (mic) lines are context only; they never trigger answers.
- **Context:** a compact profile (≤ 4k characters) and project (≤ 8k, fields ≤ 1.5k each), the
  last 12 conversation lines, the communication style (tone, length target, language, notes), and
  retrieved evidence.
- **Answers** stream first-person spoken text, then `===META===` and JSON. Evidence actually used
  is stored with excerpts. Follow-ups link to the previous answer (`parent_answer_id`).
- **Failure handling:** detection falls back to heuristics, retrieval failures answer without
  evidence, and LLM failures mark the answer `failed` with a reason. None of these stop the
  meeting.

### Live UI and review

- **Live meeting:** "Suggested answers" takes the main column. The newest answer is large type,
  with a streaming caret, a Stop button, "not in your notes" callouts and collapsible sources;
  earlier answers stack below. The transcript and sources sit in the side column.
- **Answers:** `/answers` lists meetings (project, date, counts). `/answers/[meetingId]` shows the
  questions and answers next to the full transcript.

## 6. Providers

| Concern | Interface | Default |
|---|---|---|
| LLM (detection + answers) | `LLMProvider.generate_json(system, prompt, schema)`, `stream_text(system, prompt)` | Gemini `gemini-3.5-flash` (✅ M8); `fake` for tests/e2e |
| Embeddings | `EmbeddingProvider.embed_documents(texts)` / `embed_query(text)` | Gemini `gemini-embedding-001` @768 (✅ M5); `hash` for tests |
| Speech-to-text | `Transcriber.transcribe(pcm, hints) -> Transcript` (per utterance; our VAD segments) | Gemini `gemini-3.5-flash` via `generate_content` (✅ M7); `fake` for tests |

Model names are configuration, not code.

## 7. Security

- Server binds to `127.0.0.1`; Postgres is exposed on loopback only.
- **Account:** one local account (username + Argon2id password hash) on `user_profiles`. Registration
  is closed once it exists, serialized with a Postgres advisory lock. Login failures share one
  message, and unknown usernames still burn a hash so timing doesn't reveal them.
- **Sessions:** stateless itsdangerous-signed token in an httpOnly, `SameSite=Strict` cookie
  (12 h). The signing key comes from `MEETMIND_SECRET_KEY`, or is generated once into
  `data/.secret_key` (0600).
- **CSRF:** SameSite=Strict, plus `OriginCheckMiddleware` rejecting state-changing requests whose
  `Origin` isn't allowlisted.
- **DNS rebinding:** `TrustedHostMiddleware` (Host allowlist).
- **WebSocket:** middleware requires an allowlisted `Origin`, and the `WebSocketProfileId` dependency
  consumes a single-use, 30 s ticket from `POST /auth/ws-ticket`. Failures close with 1008 before
  `accept()`. Access logs record paths only, so tickets in query strings are never logged.
- **Project-level authorization:** repositories resolve every project, meeting, document or answer
  through `project.profile_id == current_profile.id`. Resources outside that scope return 404.
- **Uploads:** size cap, extension *and* magic-byte allowlist (PDF, DOCX, MD, TXT), stored under
  `data/uploads/{project_id}/{uuid}`. The client filename is never used as a path. SHA-256 dedupe.
- Provider keys live only in backend env (`MEETMIND_*`). Nothing secret ships in frontend bundles.

## 8. Observability

Structured JSON logs with `request_id` and `meeting_id` context. Answer latency (`first_token_ms`,
`total_ms`, and end-to-end `speech_to_first_token_ms`, D56) is persisted per answer for tuning.

## 9. Milestones

| # | Milestone | Status |
|---|---|---|
| 1 | Architecture & database design | ✅ done |
| 2 | Backend foundation (app factory, DI, logging, errors, auth, health) | ✅ done |
| 3 | Frontend foundation (Next.js, Tailwind, shadcn/ui, Zustand, API client) | ✅ done |
| 4 | Profile & project management (REST + screens) | ✅ done |
| 5 | RAG (upload, extraction, chunking, embeddings, pgvector, retrieval) | ✅ done — awaiting review |
| 6 | Audio capture & binary WS streaming | |
| 7 | Transcription (partial/final, timestamps, sources) | |
| 8 | Question detection & streamed answer generation | |

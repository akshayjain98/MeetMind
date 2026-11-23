# Decision log

Short ADR-style records. Newest at the bottom.

### D1. PostgreSQL is the source of truth; ChromaDB is a derived index
Every chunk is a `project_knowledge` row, and its UUID is the Chroma vector id. The vector index can
be dropped and rebuilt from Postgres, so backups, deletes and authorization have a single authority.
**Trade-off:** chunk text is stored twice (Postgres + Chroma metadata). Acceptable at MVP scale.

### D2. Enums are VARCHAR + CHECK, not native PG enums
Adding a status later is a constraint swap in a normal transactional migration. Native enums need
`ALTER TYPE … ADD VALUE` and are awkward to remove values from. The DB still rejects invalid
values (tested).

### D3. Only final transcript segments are persisted
Partials are high-volume and superseded within milliseconds, so they're streamed to the client and
discarded. Finals are immutable (no `updated_at`).

### D4. Meeting ownership derives from project → profile
`meetings`, `transcript_segments` and `ai_answers` carry no denormalized `profile_id`, so ownership
can't drift. Authorization joins through `projects.profile_id`. That's one extra join on
low-volume paths.

### D5. Speaker role comes from audio source, not diarization
`tab` = interviewer and `microphone` = user. Keeping the sources as separate streams makes this
reliable without a diarization model. `speaker_role` is still its own column (with `unknown`), so
diarization can be added later without a schema change.

### D6. Chunk identity via partial unique indexes
Document chunks are unique on `(document_id, chunk_index)`. Project-field chunks are unique on
`(project_id, source_ref, chunk_index)`. Partial indexes avoid NULL-distinctness pitfalls, and a
CHECK constraint ties `source_type` to the presence of `document_id`.

### D7. Single user, but the profile is a real principal
The MVP supports one profile, but every project-scoped query is filtered by owner. This satisfies
"project-level authorization" now and keeps multi-profile possible without a rewrite.

### D8. Python 3.13 + uv; async SQLAlchemy 2.x with asyncpg
3.13 has broad wheel coverage for the AI/RAG stack (ChromaDB, document extractors). An async
stack fits WebSocket/streaming workloads. Alembic uses an async `env.py`.

### D9. Gemini as default LLM + embedding provider, behind protocols
Per user preference. Services depend on `LLMProvider` / `EmbeddingProvider` protocols, and model
names are configuration. The STT provider is deliberately undecided until Milestone 7.

### D10. Local Postgres via Docker on 127.0.0.1:5433
Reproducible, isolated from any host Postgres on 5432, and not reachable from the network.

### D11. Schema drift is a test failure
`tests/integration/test_migrations.py` runs Alembic's `compare_metadata` against a migrated DB and
round-trips downgrade → upgrade. A model change without a migration breaks CI.

### D12. Local account credentials live on `user_profiles`
The profile is already the authorization principal (D7), so it carries `username` and
`password_hash` rather than adding a separate accounts table. Migration 0002.

### D13. Stateless signed session cookie instead of server-side sessions
No session table and nothing to clean up. **Trade-off:** logout can't revoke a stolen token before
its 12 h expiry. Acceptable for a loopback-only, single-user app. Switch to server-side sessions if
MeetMind is ever reachable remotely.

### D14. WebSocket auth uses single-use tickets, not the cookie
Browsers can't set headers on WS upgrades, and cookie-only WS auth is vulnerable to cross-site WS
hijacking. A 30 s single-use ticket from an authenticated, Origin-checked REST call, plus an Origin
check on the upgrade, closes that gap. Tickets are held in memory, which assumes one backend process.

### D15. Pure-ASGI middleware, not `BaseHTTPMiddleware`
Request-context and origin checks must cover WebSocket upgrades and must not buffer streaming
responses (answers will stream). Pure ASGI does both.

### D16. Services commit explicitly
FastAPI has changed when yield-dependency teardown runs relative to sending the response, so commit
timing isn't left to the dependency. Services call `commit()`, and the request session rolls back
anything left over.

### D17. API tests hit the real app and the real database
They use the real middleware stack, the real lifespan and real commits, with tables truncated
around each test. Model tests keep using rollback-only transactions. WebSocket tests use Starlette's
TestClient, since httpx has no WS support.


### D18. Browser talks to one origin; Next rewrites `/api/*` to FastAPI
This keeps the httpOnly session cookie first-party and `SameSite=Strict`, with no CORS
configuration in the normal path. The backend's Origin and Host checks still apply to proxied
requests (verified by e2e). The backend URL is a server-only env var and never reaches the browser.

### D19. Client-rendered app on static shells, not server-side session reads
FastAPI owns auth. Reading the cookie in Server Components would duplicate session validation in
Node and, with Cache Components, push every page behind Suspense or `use cache: private`. Instead
`proxy.ts` does a presence-only redirect, and the backend decides authorization.

### D20. OpenAPI-generated types + openapi-fetch
One source of truth for request and response shapes. Schema export runs without a server or
database. `api:check` catches drift. All errors are normalized into `ApiError` (status, code,
message, field errors, request id).

### D21. Zustand stores created per provider, with injected dependencies
Following the Zustand guidance for Next.js, there's no module-level store that could be shared
across server renders. `createAuthStore({ api })` takes an `AuthApi` interface, so tests use a fake.

### D22. Logout is a full page load
Cache Components preserves hidden routes' state via `<Activity>`. Next's own guidance is a full
reload on logout, so nothing from the previous session survives.

### D23. shadcn/ui on Radix (Nova preset); `cn` from shadcn's own package
The `cn` dependency was checked: it's published by the shadcn maintainer from `shadcn-ui/cn`, a
drop-in for clsx + tailwind-merge. The shadcn CLI is a devDependency (code generation only).

### D24. Test toolchain pinned for Node 20.18
Vitest 4.1.12 (fixes critical advisories in Vitest 3's tinypool/mocker) + Vite 6 +
plugin-react 4. Newer Vite/plugin versions need Node ≥ 20.19. Node 20 is past end-of-life, so
upgrading to Node 22 LTS would let these float to current versions. The remaining `npm audit`
findings are moderate, in the shadcn CLI's ts-morph/minimatch (dev-only codegen).

### D25. E2E against the real stack
Playwright runs a production build plus the real backend on a freshly reset `meetmind_e2e`
database (ports 3100/8100). `scripts/reset_db.py` refuses databases not named `*_test`/`*_e2e`.
Locators are role-based, because hidden Activity routes remain in the DOM.

### D26. Multiple projects in the API, one project per meeting
The schema already allowed many projects per profile, and plain CRUD over them isn't the
"multi-project intelligence" the spec excludes. Each meeting still targets exactly one selected
project (Milestone 6), and retrieval is always filtered by that one `project_id`.

### D27. PUT (full replacement) for profile and project
Forms always hold the whole object, so PUT avoids ambiguous PATCH semantics for nested lists
(append? replace? reorder?). Payloads are small and capped.

### D28. Typed, capped JSONB sub-models
The columns stay JSONB (flexible, no join tables), but the API validates every nested shape.
Caps bound both payload size and prompt size: 20k characters per long text, and per-list maxima.

### D29. Last write wins for concurrent edits
There's a single user, and two tabs editing the same profile is the only conflict case. No
optimistic locking for now. If that's ever needed, `updated_at` can serve as an `If-Match` token.

### D30. Activity-aware data loading
Forms load once, lists refetch on show, create forms reset after success, and editors are keyed
by id (see architecture §3). These rules came from Next 16's Cache Components behavior, and the
draft-survives-navigation rule is covered by e2e.

### D31. In-process ingestion worker, not a task queue
A single asyncio consumer started in the lifespan, with jobs de-duplicated while queued. Embedding
calls are serialized, which is gentle on rate limits, and jobs on one project never race. That's
enough for one local user; no Redis/Celery to run. Durability comes from Postgres state (document
status, unembedded rows) plus a recovery job at startup, not from the queue itself. Recovery is
itself a queued job, so a database that's down at boot doesn't crash startup.

### D32. One Chroma collection per embedding model
Vectors from different models or dimensions can't share an index. The collection name is a hash
of `model_id` (e.g. `gemini:gemini-embedding-001@768`), and every row records its
`embedding_model`. Changing the model means rows get re-embedded at startup and old collections
are pruned. No migration step needed.

### D33. `gemini-embedding-001` as the default
google-genai 3.6 sends other Gemini embedding models (`-2`, `-3`) down a multimodal path that
reinterprets a list of strings. `-001` is text-only, supports retrieval task types and
`output_dimensionality`, and batches predictably. 768 dims, normalized client-side, since truncated
vectors aren't unit length. Revisit when a newer text embedding model is confirmed. It's
configuration only.

### D34. `hash` embedding provider for tests and e2e
Deterministic feature hashing (unigrams + bigrams), so the whole pipeline, including real Chroma,
runs offline in CI with stable results. It's explicitly lexical, not semantic, and never the
default.

### D35. Project fields indexed alongside documents
Interview questions are mostly about what the user typed into the project form. Indexing those
fields means retrieval works even with zero uploads, and one search covers both. Incremental
hashing keeps edits cheap.

### D36. Next `proxyClientMaxBodySize` raised to 25 MB
Next 16 buffers bodies when a proxy is active and silently truncates past 10 MB by default. Our
matcher skips `/api`, but an e2e test uploads 12 MB through the real proxy and checks the size,
so a future matcher change can't silently corrupt uploads.

### Known gaps (deliberately deferred)
- No login rate limiting / lockout. Low risk on loopback; revisit if exposure changes.
- No OCR: scanned PDFs fail with "No text could be extracted".
- If a project is deleted while one of its documents is mid-indexing, a few vectors may be
  written after the cleanup. They're unreachable, because retrieval re-checks Postgres, but they
  take space until the next model change prunes the collection.
- Real Gemini embeddings are covered by fake-client unit tests only. They need an API key for a
  live check.
- No Content-Security-Policy yet. Next's inline bootstrap scripts need a nonce setup, so it's worth
  doing once the page set stabilizes.

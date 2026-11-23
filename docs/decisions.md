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

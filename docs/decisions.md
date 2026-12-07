# Decision log

Short ADR-style records. Newest at the bottom.

### D1. PostgreSQL is the source of truth; ChromaDB is a derived index
*Superseded in part by D48: vectors now live in Postgres itself (pgvector). Postgres remains the source of truth.*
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
3.13 has broad wheel coverage for the AI/RAG stack (pgvector, document extractors). An async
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
*Superseded by D48: one `vector` column, filtered by `embedding_model`.*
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
Deterministic feature hashing (unigrams + bigrams), so the whole pipeline, including real pgvector
search, runs offline in CI with stable results. It's explicitly lexical, not semantic, and never the
default.

### D35. Project fields indexed alongside documents
Interview questions are mostly about what the user typed into the project form. Indexing those
fields means retrieval works even with zero uploads, and one search covers both. Incremental
hashing keeps edits cheap.

### D36. Next `proxyClientMaxBodySize` raised to 25 MB
Next 16 buffers bodies when a proxy is active and silently truncates past 10 MB by default. Our
matcher skips `/api`, but an e2e test uploads 12 MB through the real proxy and checks the size,
so a future matcher change can't silently corrupt uploads.

### D37. Browser → backend WebSocket directly, not via the Next proxy
The ticket authenticates the socket, so it doesn't need the cookie or the same origin. A direct
connection avoids depending on Next's handling of WS upgrades on rewrites. The backend still
enforces Origin. The URL comes from `NEXT_PUBLIC_MEETMIND_WS_URL`, falling back to this host
on port 8000.

### D38. Resample in TypeScript on the main thread, not in the worklet or via AudioContext rate
Two other options were rejected. `AudioContext({sampleRate: 16000})` fails in Firefox when connected
to a 48 kHz MediaStream. Logic inside the worklet can't be unit-tested or shared. The worklet only
downmixes and batches; the resampler, PCM conversion and framing are pure, tested TS (about 32k
samples/s, which is negligible).

### D39. 100 ms frames with a 12-byte header
That's 10 messages per second per source: low overhead and latency well under typical STT
endpointing. Sequence numbers plus a shared capture clock let the server detect loss and align
the two sources for the transcript timeline (M7).

### D40. One live connection per meeting; newest wins
A reconnect after a network blip often arrives before the server notices the old socket died.
Takeover (4409 to the old one) makes reconnects reliable, and a stale tab can't hijack the meeting
silently because it's told and stops.

### D41. Disconnect ≠ end
A dropped connection leaves the meeting `live` for reconnect. Ending is explicit (stop message or
REST). A meeting left live by a crashed browser can be ended later; auto-ending stale meetings can
come with the meeting history UI (M8).

### D42. Capture controller outside React
Cache Components cleans up hidden routes' effects. Capture tied to the meeting page would stop
whenever the user glanced at another screen. The controller and its store sit in the authenticated
layout instead; React only renders snapshots.

### D43. Real-browser e2e for audio
Chromium's fake media flags (`--use-fake-device-for-media-stream`, `--auto-accept-this-tab-capture`)
run the real getUserMedia/getDisplayMedia → AudioWorklet → resampler → WebSocket → backend path in
CI, asserting server-confirmed audio and a moving level meter.

### D44. Gemini STT: our VAD + one `generate_content` call per utterance, not the Live API
The user chose Gemini for STT. Two Gemini options were considered:
- **The Live API.** Per the SDK, the Gemini API's live model (`gemini-3.1-flash-live-preview`) is
  conversational and audio-only. It would generate, and bill, spoken replies to the interviewer
  that we'd discard, and its sessions expire and need resumption.
- **Per-utterance transcription (chosen).** It has no side effects, uses the stable API and is
  easy to test. Our segmentation also gives exact timestamps and clean turn boundaries, which
  question detection (M8) needs anyway.

Trade-off: finals arrive after the 700 ms pause plus about one request of latency, and partials
cost extra requests. Partials can be disabled with `MEETMIND_STT_PARTIALS=false`. The experimental
streaming "interactions" API and the dedicated `gemini-3.5-transcribe` model exist in google-genai
3.6, but I couldn't verify them without a key. The `Transcriber` interface lets either, or another
vendor, replace this later.

### D45. Energy VAD with an asymmetric noise floor
No ML VAD dependency (no torch or onnx models in the request path). The floor falls instantly and
rises slowly (2 dB/s), which absorbs constant hum while sustained speech can't raise the floor to
its own level. A percentile floor was tried first and failed exactly that second case in tests.

### D46. Per-source final workers
Ordering is guaranteed within a source; across sources, the timeline is `start_ms`. This keeps
one slow request from delaying the other speaker's transcript.

### D47. Transcription errors are non-fatal
An STT outage shouldn't stop capture or end the meeting. Audio keeps streaming, failed utterances
are discarded, and the user sees a throttled warning.

### D48. pgvector instead of ChromaDB
*(Supersedes the derived-index part of D1, and D32.)*
Embeddings moved into Postgres: a dimensionless `vector` column on `project_knowledge`, next to the
chunk it belongs to. One store instead of two means a chunk and its vector commit or roll back
together, cascades delete both, backups cover both, and the `project_id` filter is plain SQL.
That removes the reconcile-after-search step and the stale-vector cases. It also drops a heavy
dependency (chromadb and its transitive deps).
- **Mixed models.** The column has no fixed dimension, because the model (and so the dimension)
  is configuration. `embedding_model` records the producer, and every search filters on it, so
  vectors of different models or sizes are never compared. A CHECK keeps `embedding` and
  `embedding_model` set or unset together. A model change re-embeds in place at startup.
- **Exact search, no ANN index.** Search is a sequential scan of one project's rows (btree on
  `project_id`), which is fast for a single user's projects and gives exact results. HNSW with a
  per-project post-filter could miss hits, and HNSW on `vector` caps at 2,000 dims anyway. If a
  project ever grows to ~100k chunks, add a partial expression index per model (e.g.
  `USING hnsw ((embedding::vector(768)) vector_cosine_ops) WHERE embedding_model = '…'`).
- **Image.** `pgvector/pgvector:0.8.1-pg17` (Debian) replaces `postgres:17-alpine`. The old
  musl data directory isn't collation-safe under glibc, so data moved by `pg_dump`/`pg_restore`
  into a new volume (`meetmind-pgvector-data`). The old volume is left untouched as a rollback.
- **Data migration.** Revision 0003 adds the column and marks rows unembedded. A one-off script
  copied the old Chroma vectors back by row id (since removed; see git history), and anything it
  couldn't fill was re-embedded by startup recovery.

### D49. Question detection: local backchannel filter, then a structured LLM call
"Okay", "great" and similar never cost a model call. Everything else goes to the LLM with JSON
output: `is_question`, `category`, a self-contained rewrite and `is_follow_up`. The rewrite is how
follow-ups like "why that one?" become answerable, and the category keeps logistics ("can you
hear me?") and small talk from triggering answers. If the LLM fails, obvious questions (a "?",
wh-words, "tell me about…") are still answered verbatim.

### D50. Turns: answer immediately if it reads like a question, otherwise wait 1.5 s
The interviewer's consecutive final segments form one turn. A turn that already looks like a
question is processed at once (latency matters most). Otherwise the copilot waits
`MEETMIND_COPILOT_TURN_GAP_MS`, and the timer is cancelled while the interviewer is still
speaking, so a statement followed by a question becomes one turn.

### D51. Streamed answer with a metadata trailer, not JSON mode
Structured output can't stream readable text. The model streams the answer, then a
`===META===` line and one JSON object (`missing_information`, evidence labels used). A
splitter holds back a delimiter-sized tail, so the marker never flashes on screen, and malformed
metadata degrades to "none" without losing the answer.

### D52. Grounding is enforced by inputs and rules, and made visible
The prompt holds only the profile, the project and retrieved evidence `[E1]..[En]`, plus explicit
rules: never invent numbers, names, technologies or achievements; phrase gaps honestly; list
missing facts. The UI shows "Not in your profile or project notes: …" and the sources actually
used, so the user can see what an answer rests on. Transcript and document text is tag-escaped,
so it can't close a section and pose as instructions. Claims aren't verified after generation;
that would be the next step if needed.

### D53. One active answer; new question cancels, user can cancel; everything persisted
Cancelling the asyncio task propagates into the provider stream. Cancelled answers keep their
partial text with status `cancelled`, and failures keep `error_message`. Latency (first token,
total) is recorded per answer for tuning.

### D54. Duplicate suppression: normalized hash plus word-overlap similarity, 10-minute window
Interviewers repeat or rephrase. An exact match after normalization (lowercase, no punctuation,
leading fillers dropped), or ≥ 0.8 Jaccard overlap of content words, points back to the earlier
answer, which flashes, instead of generating a new one. That's cheap and deterministic, with no
embedding call in the hot path. Recent answers are reloaded on reconnect.

### D55. Fake LLM and scripted fake STT for tests and e2e
`MEETMIND_LLM_PROVIDER=fake` detects questions with the same heuristics and answers by quoting
the top retrieved evidence. `MEETMIND_STT_FAKE_SCRIPT` makes the fake STT "hear" fixed lines.
Together they run the whole loop, from browser audio to a streamed grounded answer, in CI with no
key, while Gemini is covered by fake-client unit tests (retries, thinking fallback, retrying a
stream only before its first chunk).

### D56. Answer latency is measured from the end of speech, and trimmed on the critical path
`first_token_ms` only covers generation. What the candidate feels starts earlier: the VAD's
silence wait, transcription, detection and retrieval all come first. The transcription consumer
stamps each utterance when the VAD ends it and passes that time to the copilot, which stores
`speech_to_first_token_ms` on the answer (the meeting review shows it and the median). Logs carry
`detect_ms` and the time from speech end to detection.

Two cuts on that path:
- **Retrieval overlaps detection.** Evidence is fetched for the raw turn while detection runs and
  reused for the answer, unless detection marks a follow-up whose standalone rewrite differs
  noticeably (similarity < 0.6). Then the rewrite is searched again: "why that one?" has nothing
  to search on. Backchannels skip the prefetch, and a prefetch that's not needed gets cancelled.
- **One warm Gemini connection pool.** Each provider had its own `genai.Client`, and httpx drops
  idle connections after 5 s, so answer and query-embedding calls after a pause paid a fresh TLS
  handshake. All providers now share one client with a 120 s keep-alive (transcription traffic
  keeps it warm), and the copilot warms the LLM connection when a meeting starts.

A partial transcription still in flight when its utterance ends is cancelled: its text would be
dropped anyway.

### Known gaps (deliberately deferred)
- No login rate limiting / lockout. Low risk on loopback; revisit if exposure changes.
- No OCR: scanned PDFs fail with "No text could be extracted".
- Audio produced while reconnecting is dropped (counted), not buffered and replayed.
- Tab audio capture needs Chromium (Chrome/Edge). Firefox and Safari can't share tab audio, so
  only the mic works there.
- Meetings left `live` by a crashed browser stay live until ended manually.
- Real Gemini transcription hasn't been exercised live yet (no API key during development).
  The request shape is unit-tested against a fake client, and the default model is configurable
  (`MEETMIND_STT_MODEL`).
- Utterances that fail transcription are dropped, not retried later.
- Without headphones, the mic picks up the interviewer too, which produces duplicate "You" lines.
- Real Gemini question detection and answer generation haven't run against the live API yet (no
  key during development). Default `MEETMIND_LLM_MODEL=gemini-3.5-flash`.
- Answers aren't fact-checked after generation (D52). Grounding relies on inputs and rules.
- No manual "ask" box: answers only come from detected interviewer speech.
- Real Gemini embeddings are covered by fake-client unit tests only. They need an API key for a
  live check.
- No Content-Security-Policy yet. Next's inline bootstrap scripts need a nonce setup, so it's worth
  doing once the page set stabilizes.

### D57. Answers are an opening sentence plus talking points, and the user can steer them
A paragraph can't be read aloud while it's still streaming. The answer now starts with one
sentence to say immediately, then "- " talking points to glance at. The card parses this layout
and still shows older one-paragraph answers as before. While nothing has arrived yet, the card
offers a natural filler line in place of "Thinking…". The user can also force an answer for the
latest turn when detection misses it, and redo an answer shorter or longer, by button or single-key
hotkey. These control messages are handled in background tasks, so detection never blocks the
socket's audio intake. A redo's length lives in memory: after a reconnect, a redo starts from the
profile's default length. **Trade-off:** filler lines are English-only for now.

### D58. Prepared answers are matched by question embedding and served without generation
Before the interview, the model suggests likely questions about the project (or the user adds
their own). Each one gets a grounded answer from the live answer generator, and its question
gets an embedding. Rows live in `prepared_answers`, and a `PrepWorker` (in-process, like
ingestion) does the work, three answers at a time. During a meeting, the copilot looks up the
nearest prepared question at the same moment as evidence retrieval. A `CachedQueryEmbedder`
lets both share one embedding request, so the lookup adds no embedding latency. If detection
confirms a question and the cosine similarity is at least `copilot_prepared_min_score` (0.87),
the prepared answer is recorded as a completed answer (`prepared_answer_id`, `llm_model`
"prepared") and shown at once, with no model call. A rewritten follow-up is looked up again under
its standalone wording. A redo (shorter/longer) always generates fresh, which gives the user a way
out of a poor match. Edited answers are never overwritten.
**Trade-off:** a high threshold misses paraphrases (they're just generated as before), while a low
one serves an answer to a neighbouring question. Every lookup logs its best score
(`prepared_lookup`) so the threshold can be tuned with real interviews.

### D59. The mini window is a Document Picture-in-Picture portal, not a second page
"Pop out answers" opens an always-on-top window (Chrome/Edge Document Picture-in-Picture), so the
answer stays readable above the video call. React renders into it with `createPortal` from the
meeting screen, so it shares the live store: no second socket, no syncing between windows. The
page's stylesheets, theme and font classes are copied in when it opens, and theme changes follow
it. Hotkeys listen on both windows, so they work in whichever one has focus. The "typing in a
field" check avoids `instanceof HTMLElement`, which fails across windows. The window closes when
the meeting ends. Browsers without the API don't show the button.
**Trade-off:** Chromium only. Firefox and Safari don't support Document PiP yet, but live tab-audio
capture already requires Chrome or Edge.

### D60. Typed lookups run beside the spoken answer and stay out of question tracking
Mid-interview, the user can type a quick question ("p99 latency?") and get the fact from their
notes, silently. It's an `ask` message on the meeting socket. The copilot answers it with
`LOOKUP_SYSTEM` (at most two lines, facts first, "Not in your notes." when they don't say) using
the same retrieval and grounding as spoken answers, and skips question detection. The answer is
stored with `origin = "typed"` (migration 0006), so the review screen can tell lookups apart.
A lookup doesn't cancel the spoken answer being written: the user may be reading it aloud. It
doesn't take part in duplicate suppression or follow-up linking, which track the interviewer's
questions, and it can't be redone shorter or longer. `/` focuses the box in the page or the mini
window, and Esc leaves it so the single-key shortcuts work again.

### D61. Technical and behavioural questions get an outline, chosen by the detected category
Detection already sorts questions into categories. For `technical` (including system design) the
talking points follow Approach → Why → Trade-off → Numbers → Example from my project. For
`behavioral` they follow STAR (Situation → Task → Action → Result). Other questions keep the
free-form layout. The outline goes in a `<format>` tag in the per-question prompt, so the system
prompt doesn't change. The model leaves out a label the materials can't support rather than
inventing its content. The category is carried through "answer now", redos and prepared answers,
so a redo keeps its outline. The UI shows any short capitalised "Label: text" point with the
label in bold, so there's no schema change.
**Not covered:** prepared answers are written without a category, so they don't get outlines.
That would need the question-suggestion step to classify each question.

### D62. A Settings page for answer speed, answer style and the mini window
Per-user settings live in a `copilot_settings` JSON column on the profile (migration 0007), behind
`GET/PUT /api/v1/settings`, separate from the profile so a profile save can't wipe them. Unknown
or invalid stored values fall back to defaults instead of breaking a meeting (`load_settings`).
- **Answer speed** (`fastest` / `balanced` / `careful`). `balanced` is the server's configured
  timing (`MEETMIND_COPILOT_TURN_GAP_MS`, now 900 ms instead of 1500, and
  `MEETMIND_STT_PARTIAL_INTERVAL_MS`, 1500 ms instead of a fixed 2000). `fastest` caps the turn
  gap at 400 ms, refreshes live captions every second, and starts writing the answer during
  detection for any turn of 5+ words, not only question-like ones. `careful` waits at least 2 s.
  The presets move away from the server's values (`app/copilot/tuning.py`), so an operator's
  tuning still applies. Read when the meeting socket starts.
- **Answer style**: `script` (the new default) asks for sentences to read out word for word, one
  per line, with no bullets or labels and symbols spelled out; `points` is the D57 layout.
  Outlines (D61) still set the order in script mode, but their labels aren't printed.
- **Mini window**: text size, and whether to show the interviewer's words as they speak. These
  are display-only and apply at once: the Settings page publishes changes to a shared client
  store that the meeting screen reads.
**Trade-off:** `fastest` pays for more discarded generations and now and then answers a statement.

### D63. The UI is told as soon as a turn is being considered
The copilot emits `copilot_state` `thinking` (with the turn's text) when it starts on a
non-backchannel turn, and `idle` if that turn ends without an answer or a duplicate pointer.
Before this, nothing changed on screen between the interviewer finishing and the answer starting,
which is what made recognition feel late even when it wasn't. The UI shows one status strip in
the page and the mini window: listening → interviewer talking (with their live words) → question
heard, writing → read this out loud → ready. The heuristic that skips the turn gap also learned
contractions ("what's…", "how's…") and polite requests ("I'd like to hear about…"), which used to
wait out the full gap whenever transcription left off the question mark.

### D64. The mini window is laid out for a first-time user
Top: the status strip. Middle: "They asked: …", a "Say this" label and the answer in large text,
one line per sentence. Bottom: labelled buttons with their keys (Answer now, Stop, Shorter,
Longer) and the lookup box. A short guide (three steps plus the keys) shows the first time and
stays one click away behind a help button; dismissing it is remembered in `localStorage`.

### D65. Reconnects carry the unanswered turn over; the spoken answer stays in front
- **Hand-over.** A connection can close while the meeting goes on, for example after a network
  blip. When it does, the copilot stops first and gives back the interviewer turn it hadn't
  answered yet: the turn still waiting out its pause, or still in detection. Transcription then
  drains, and its last finals go the same way. All of it goes to `SessionRegistry.hand_over`.
  If a connection is live, it adopts the turn at once. Otherwise the turn waits up to 60 s for
  the next connection to claim the meeting. Before this, the old copilot answered into a closed
  socket, and the new one never heard the question. A segment the new copilot already loaded as
  history is taken as a turn instead, and isn't repeated in the history.
- **Stop order.** Consumers stop downstream first. Ending a meeting stops the copilot before
  transcription drains, so the drain no longer starts paid answers on an ended meeting.
- **Older connections lose.** The registry numbers connections as they arrive. A slow attempt
  the client gave up on can finish starting after its replacement. When it does, it closes
  itself (4409) instead of taking the meeting over. On the client, a timed-out attempt closes
  its socket, and late messages from any socket that isn't current are ignored.
- **Client state on a drop.** Partials, "speaking" flags and `thinking` belonged to the old
  connection and are cleared, so the status strip can't stay stuck on "writing…".
- **Which answer the live controls act on.** The mini window, the status strip and the hotkeys
  follow the newest spoken answer. A lookup typed during it shows underneath and never pushes it
  away. Stop targets the spoken answer while it is being written, then the lookup.

### D66. Prepared answers follow the answer style; settings save one change at a time
- **Style of prepared answers.** A prepared answer records the style it was written in
  (`prepared_answers.answer_style`). The live copilot doesn't serve a generated one in the other
  style; it generates instead. Changing the style re-queues every project's prep, so those
  answers are rewritten. Answers the user edited are theirs and are served as they are. Rows from
  before this change have no style, so they're rewritten once, picked up by the prep worker's
  recovery at startup.
- **Existing users keep points.** Migration 0008 gives profiles that never chose a style the
  layout they had before D62 (`points`). New users still start on `script`.
- **`PATCH /settings`** takes only the settings to change; the rest keep their saved values. The
  Settings page sends its saves one at a time, so quick changes can't arrive out of order. If one
  fails, only that setting goes back.
- **"Answer now" during an earlier turn.** If a turn is still being handled when the user presses
  it, the pending turn is flagged, so whichever call takes those segments answers them. Before,
  the pause's own task could take them unforced, and detection could drop the request silently.
- **Reconnecting.** "Answer now" and the lookup box are disabled until the connection is back,
  instead of silently dropping what was sent. Text already typed stays in the box.

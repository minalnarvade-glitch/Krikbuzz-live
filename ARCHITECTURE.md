# ARCHITECTURE — KRIKBUZZ LIVE

> **Tagline:** Every Ball. Every Fan. Every Moment.
> **Challenge:** India AI Open — Full Stack Developer Round 2
> **Design Style:** Event-Sourced Scoring + Single-WS Real-Time Fan-Out + Database-Grounded AI

---

## 1. High-Level System Architecture

```mermaid
flowchart TB
    Fan["Fan Browser / Mobile\nNext.js 16.5.3 + TS + Tailwind + Zustand"]
    Admin["Admin Browser\nSimulator & Ops Control"]

    subgraph FE["Frontend (D:\\K\\frontend)"]
        MC["Match Centre /matches/[id]"]
        WSHook["useMatchWebSocket\n(1 connection per match)"]
        UI["Scoreboard | Ball Feed | Commentary\nChat | Predictions | Leaderboard | Ask AI"]
        MC --> WSHook
        MC --> UI
    end

    subgraph BE["Backend (D:\\K\\backend — FastAPI)"]
        REST["REST API (/api/*)"]
        WSEP["WebSocket Endpoint\n/ws?matchId=<id>&since=<seq>"]
        Auth["Auth & RBAC\nJWT HS256 + bcrypt"]
        Engine["scoring_engine.py\n(atomic event recording)"]
        Sim["DemoSimulatorManager\n(asyncio.Lock + PG advisory lock)"]
        WSMgr["MatchWebSocketManager\n(bounded queue + monotonic dedup)"]
        Pred["predictions.py\n(lock + idempotent scoring)"]
        Chat["chat.py + SlidingWindowRateLimiter\n(5 msgs / 10s / user)"]
        Mod["moderation.py\n(Gemini JSON + fallback)"]
        Comm["commentary.py\n(async post-commit task)"]
        Ask["ask_match.py\n(DB-first + numeric guard)"]
    end

    subgraph Data["Persistence & External AI"]
        PG[("PostgreSQL 18.6 (local)\n16 (Docker target)")]
        Gemini["Google Gemini REST API\n(optional, timeout-bounded)"]
    end

    Fan --> FE
    Admin --> FE
    UI -->|HTTP + Bearer JWT| REST
    WSHook <-->|Native WS| WSEP

    REST --> Auth
    REST --> Engine
    REST --> Pred
    REST --> Chat
    REST --> Ask
    Sim --> Engine

    Engine -->|1. Atomic Commit| PG
    Engine -->|2. Post-commit ball event| WSMgr
    Engine -.->|3. Fire-and-forget task| Comm
    Engine -->|4. Over/Innings complete| Pred

    Chat --> Mod
    Mod -.->|Optional classify| Gemini
    Chat -->|Approved only| PG
    Chat -->|Post-commit| WSMgr

    Comm -.->|Optional 1-line| Gemini
    Comm -->|Own DB session| PG
    Comm -->|Post-commit| WSMgr

    Pred -->|Tx-safe score| PG
    Pred -->|Post-commit| WSMgr

    Ask -->|Parameterized SQL| PG
    Ask -.->|Optional phrasing polish| Gemini

    WSMgr --> WSEP
```

---

## 2. Core Architectural Principles

### 2.1 Event-Sourced Scoring Engine (`scoring_engine.py`)
- **`ball_events` is the single immutable source of truth.** Runs, wickets, overs, legal balls, run rate, target, fall of wickets, batter/bowler figures, and prediction actuals are always derived from `ball_events` ordered by `sequence_number`.
- **Concurrency safety:** Every `record_ball_event()` call locks the active `match_progress` and `innings` rows (`SELECT ... FOR UPDATE`), ensuring strict monotonic `sequence_number` assignment even under simultaneous requests.
- **Idempotency:** Each delivery carries a UUID `event_id` (`UNIQUE`). Retries return the existing persisted result with `duplicate: true` without mutating state or re-broadcasting.
- **Cricket correctness built in from day 1:**
  - Wides & no-balls do **not** increment legal ball count.
  - Byes & leg-byes count toward team runs, **not** batter runs or bowler runs conceded.
  - Strike rotation on odd runs and over completion; non-striker run-outs clear only the dismissed batter's slot after rotation.
  - Free-hit tracking across wides/no-balls within the same innings.
  - Fall of wickets recorded against the actual `scored_inning` before any innings transition.

### 2.2 Continuous Demo Simulator (`simulator.py`)
- Seeded idempotently with public slug **`demo`** (`matches.slug`, `UNIQUE`, indexed).
- Managed inside FastAPI `lifespan`:
  - **Within one process:** `asyncio.Lock` prevents duplicate tasks.
  - **Across multiple workers:** PostgreSQL session-level `pg_try_advisory_lock(733142001)` on an `AUTOCOMMIT` connection ensures only one leader generates balls.
- Calls the exact same `scoring_engine.record_ball_event()` — zero duplicate scoring code.
- **Infinite loop without data loss:** When innings 2 completes, the completed match's slug moves to `demo-archive-<id>-<ts>` (preserving 100% of its `ball_events`, `predictions`, `chat_messages`, and `ball_commentary`), and a fresh live `slug="demo"` match starts with batting order swapped.
- Interval configurable via `DEMO_BALL_INTERVAL_SECONDS` (default `2.5s`, satisfying `<= 3s`).

---

## 3. Realtime WebSocket & Missed-Ball Replay Design

```mermaid
sequenceDiagram
    participant C as Client (useMatchWebSocket)
    participant W as /ws Handler
    participant M as MatchWebSocketManager
    participant DB as PostgreSQL

    C->>W: Connect /ws?matchId=demo&since=10
    W->>DB: Resolve "demo" -> match_id
    W->>M: 1. subscribe(match_id, ws, since=10)
    Note over M: Bounded Queue (max 256) active BEFORE DB query
    par Concurrent Simulator Commit
        DB-->>M: broadcast_match(seq=12) buffered in queue
    and Historical Replay
        W->>DB: 2. get_balls_since(match_id, since=10)
        DB-->>W: [seq=11, seq=12]
    end
    W->>C: 3. Send replay seq=11 (last_sent_seq = 11)
    W->>C: 3. Send replay seq=12 (last_sent_seq = 12)
    W->>C: 4. Drain queue: skip seq=12 (duplicate!)
    W->>C: 5. Stream live events (seq=13, 14, ...)
```

### Race-Condition & Reliability Guarantees
1. **Subscribe before replay** — no ball committed during the SQL replay query can ever be missed.
2. **Monotonic deduplication** — `ClientSubscription.send_event()` drops any `type: "ball"` frame where `seq <= last_sent_seq`.
3. **Bounded per-client queue (`256`)** — `broadcast_match()` uses non-blocking `put_nowait()`. A slow/stalled client never delays other fans or the simulator; on overflow it closes with WebSocket code `1013` so it reconnects cleanly from its last processed `seq`.
4. **Post-commit broadcast only** — `ball`, `commentary`, `chat_message`, and `leaderboard_update` events are emitted strictly **after** `await db.commit()` and `await db.refresh(...)`.
5. **Frontend single-hub ownership** — `/matches/[id]` maintains **one** `useMatchWebSocket` instance with exponential backoff (`1s → 15s`, `MAX_RETRY_MS=15000`), persisting `lastBallSeq` across reconnects and routing events cleanly to every child panel.

---

## 4. AI Architecture (Strict Grounding + Safe Fallbacks)

All AI features share `GEMINI_API_KEY` and `GEMINI_MODEL` (`gemini-3.8-flash`), enforce async HTTP timeouts (`4.0s` via `httpx`), never log raw user text or API keys, and degrade gracefully to deterministic logic if Gemini is unconfigured, times out, errors, or fails validation.

| Feature | Execution Path | Grounding / Safety Check | Fallback |
|---|---|---|---|
| **Chat Moderation** | Sync within `POST /chat`, **after** `5/10s` rate limit | Hard-block pre-check (threats, hate speech, sexual harassment, harassment, profanity, PII, spam) + Gemini structured JSON `{allowed, category, reason}` | Conservative rule-based policy allowing cricket idioms (*"kill the chase"*, *"killer yorker"*, *"dead ball"*) |
| **Ball Commentary** | **Async background `asyncio.Task`** after `ball` commit & WS broadcast (independent DB session) | Single short line (`<= 240` chars); rejects outputs claiming unsupported `four`/`six`/`wicket` or offensive words | Sequence-varied deterministic commentary derived from verified ball fields |
| **Ask the Match** | Sync **database-first** pipeline in `POST /ask` | Parameterized SQLAlchemy queries compute all stats; optional Gemini phrasing polish must pass numeric-token subset check; prompt-injection guard | Exact deterministic answer, or strict refusal: *"I don't have enough verified match data to answer that question."* |

---

## 5. Security Architecture

- **Passwords:** `bcrypt` (12 rounds) with byte-level UTF-8 safe truncation at 72 bytes.
- **JWT:** HS256 signed with env-only `SECRET_KEY` (no fallback; `>= 32` non-placeholder chars enforced when `ENVIRONMENT=production`).
- **RBAC:** Public signup hard-forces `role = fan`. Protected dependencies return clean `401` (missing/invalid token) and `403` (wrong role). Admin accounts created only via `python -m db.seed` using env credentials.
- **HTTP Hardening:** Baseline headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(self), geolocation=()`) on both FastAPI and Next.js (`microphone=(self)` allows optional same-origin Voice Ask while keeping camera, geolocation, and unrelated origins blocked); generic `500` handler prevents stack-trace leakage.
- **Data Privacy:** Public leaderboards, chat history, and Ask Match never expose emails, password hashes, tokens, or other fans' un-scored predictions.
- **Containers:** Non-root runtime users, `.dockerignore` files excluding `.env` and caches, Next.js `output: 'standalone'`.

---

## 6. Scalability & Trade-Offs

| Area | Single-Process Design (Round 2) | Production Multi-Instance Path |
|---|---|---|
| WebSocket fan-out | In-memory `MatchWebSocketManager` | Optional `RedisWebSocketBridge` implemented (`services/redis_pubsub.py`, mock-tested; requires real Redis server & `pip install redis`) |
| Chat rate limiter | `asyncio.Lock` + monotonic `deque` per `user_id` | Swap to Redis sorted-set / Lua sliding window |
| Demo simulator | Already multi-worker safe via PG advisory lock | Optionally run in a dedicated worker container |
| Commentary tasks | In-process `asyncio.Task`, drained on shutdown | Optional durable queue + retry cron for `status='failed'` |
| Scoring writes | `SELECT ... FOR UPDATE` on PostgreSQL | Already safe across concurrent workers |

**Why this design?** It satisfies every Round 2 requirement with maximum correctness, zero unnecessary infrastructure, fast local startup on Windows, and clean seams for horizontal scaling.

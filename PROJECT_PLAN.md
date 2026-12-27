# PROJECT PLAN — KRIKBUZZ LIVE

> **Tagline:** Every Ball. Every Fan. Every Moment.
> **Challenge:** India AI Open — Full Stack Developer Round 2
> **Workspace:** `D:\K` (Clean Greenfield Build)
> **Status:** Planning & Architecture Complete — Awaiting Approval Before Phase 1

---

## 1. Vision & Scope

**Krikbuzz Live** is a real-time, audience-first cricket platform built from scratch with zero legacy bloat. Every live delivery, score, prediction, chat message, commentary line, and AI answer is backed by **PostgreSQL** as the single source of truth, streamed live via **native WebSockets**, and safeguarded by **server-side validation, RBAC, rate limiting, and deterministic AI fallbacks**.

---

## 2. Core Feature Requirements

| # | Feature | Key Guarantees |
|---|---|---|
| 1 | **Authentication & RBAC** | `POST /api/auth/signup` (always creates `fan`) & `POST /api/auth/login` returning `{token, user}`. bcrypt (12 rounds, UTF-8 72-byte safe), HS256 JWT, env-only `SECRET_KEY`, admin created exclusively via controlled seed script. |
| 2 | **Live Cricket Scoreboard** | Event-sourced from immutable `ball_events`. Exact legal-ball overs, extras (wide, no-ball, bye, leg-bye), wickets (incl. non-striker run-out), run rate, target, striker/non-striker, bowler. |
| 3 | **Automatic Demo Simulator** | Persistent match with public slug `demo`. Runs continuously via FastAPI lifespan background task (`>= 1` ball every 3s), loops indefinitely by archiving completed matches and starting fresh matches with swapped batting order. Single-task (`asyncio.Lock`) + multi-worker safe (`pg_try_advisory_lock`). |
| 4 | **Ball-by-Ball Updates & Replay** | Strictly increasing integer `sequence_number` per match. `GET /api/matches/{id}/balls?since={seq}` returns missed persisted balls in ASC order. |
| 5 | **WebSocket Broadcast & Reconnect** | Exact endpoint `/ws?matchId={id}&since={seq}`. Subscribe-before-replay buffering prevents lost/duplicate events during reconnect races. Bounded per-client queues (`256`) prevent slow clients from stalling live fans. |
| 6 | **Fan Predictions & Leaderboard** | Next-over run buckets: `0-5`, `6-10`, `11+`. One prediction per fan per match/innings/over (`UNIQUE`). Locked once ANY delivery in that over is recorded. Auto-scored on over/innings completion (`10` exact, `3` adjacent, `0` miss). Deterministic leaderboard without private emails. |
| 7 | **Realtime Fan Chat & AI Moderation** | Fan-only `POST /api/matches/{id}/chat`. Global per-user sliding-window limit (**5 msgs / 10s** → HTTP `429` + `Retry-After`). Gemini structured moderation + conservative deterministic fallback (HTTP `422` on abuse/PII/spam, never stored or broadcast). Cursor-paginated history. |
| 8 | **Async AI Ball Commentary** | Triggered strictly **after** `BallEvent` commits and `type: "ball"` broadcasts via fire-and-forget `asyncio.Task` with its own DB session. Fact validator blocks hallucinated boundaries/wickets. Deterministic sequence-varied fallback. |
| 9 | **Ask the Match AI** | Fan-only `POST /api/matches/{id}/ask`. Database-first pipeline (parameterized SQLAlchemy only — never AI-generated SQL). Optional Gemini phrasing polish checked for numeric grounding. Prompt-injection guard and honest refusal on unsupported questions. |
| 10 | **Responsive Fan Frontend** | Next.js 14 App Router, TypeScript, Tailwind CSS, Zustand, Framer Motion. Single shared `useMatchWebSocket` connection on `/matches/[id]` fanning out all event types across scoreboard, ball feed, commentary, chat, predictions, leaderboard, and Ask Match. Mobile-first (`390px+`), accessible ARIA labels, loading/empty/error states. |

---

## 3. Clean Technology Stack (Zero Unused Dependencies)

- **Frontend (`D:\K\frontend`):** Next.js 14 (App Router), TypeScript 5, Tailwind CSS 3, Zustand, Framer Motion, Lucide React, Axios.
- **Backend (`D:\K\backend`):** Python 3.11+, FastAPI, Uvicorn, SQLAlchemy 2.0 Async (`DeclarativeBase`), Pydantic v2 (`ConfigDict`, `@field_validator`), Alembic, asyncpg, psycopg2-binary, httpx, bcrypt, python-jose, python-dotenv.
- **Database:** PostgreSQL 16 (with isolated in-memory SQLite + async shim or test Postgres for pytest).
- **Realtime:** Native FastAPI / Starlette WebSockets.
- **AI:** Google Gemini REST API (`httpx`, optional `GEMINI_API_KEY`; full deterministic fallbacks).
- **Testing:** pytest, pytest-asyncio, httpx, websockets, `tsc --noEmit`, `next build`.

---

## 4. Planned Repository Layout

```text
D:\K\
├── PROJECT_PLAN.md
├── ARCHITECTURE.md
├── DATABASE_SCHEMA.md
├── API_DOCUMENTATION.md
├── DEVELOPMENT_ROADMAP.md
├── README.md
├── .env.example
├── .gitignore
├── docker-compose.yml
├── backend/
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── requirements.txt
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   ├── main.py
│   ├── core/
│   │   ├── config.py          # Typed env settings (no hardcoded secrets)
│   │   └── security.py        # bcrypt (UTF-8 safe) + JWT HS256
│   ├── db/
│   │   ├── session.py         # AsyncEngine, AsyncSessionLocal, get_db
│   │   ├── models.py          # SQLAlchemy 2.0 DeclarativeBase models
│   │   └── seed.py            # Idempotent admin seeder (env-only creds)
│   ├── schemas/               # Pydantic v2 request/response schemas
│   ├── api/
│   │   ├── deps.py            # get_current_user, get_current_fan, get_current_admin
│   │   ├── health.py          # GET /api/health, /api/health/db
│   │   ├── auth.py            # POST /api/auth/signup, /login, GET /me
│   │   ├── matches.py         # matches, balls, predictions, leaderboard, chat, commentary, ask, simulate
│   │   └── ws.py              # WebSocket /ws?matchId=<id>&since=<seq>
│   ├── services/
│   │   ├── scoring_engine.py  # Single source of truth for ball recording & state
│   │   ├── scorecard.py       # Derived scorecard, run rate, FOW, replay serializer
│   │   ├── simulator.py       # Demo match seeder & continuous background loop
│   │   ├── ws_manager.py      # Per-match fan-out, bounded queue, dedup
│   │   ├── predictions.py     # Locking, idempotent scoring, leaderboard
│   │   ├── chat.py            # Persistence, cursor pagination, 5/10s rate limiter
│   │   ├── moderation.py      # Gemini structured classifier + deterministic fallback
│   │   ├── commentary.py      # Async background generator + fact validator
│   │   └── ask_match.py       # DB-first Q&A + numeric anti-hallucination guard
│   └── tests/
│       ├── conftest.py
│       ├── test_auth_health.py
│       ├── test_scoring_simulator.py
│       ├── test_ws_replay.py
│       ├── test_predictions.py
│       ├── test_chat_moderation.py
│       └── test_ai_features.py
└── frontend/
    ├── Dockerfile
    ├── .dockerignore
    ├── next.config.js         # output: 'standalone' + security headers
    ├── package.json
    ├── tsconfig.json
    ├── tailwind.config.js
    ├── public/
    │   └── favicon.svg
    ├── src/
    │   ├── app/
    │   │   ├── layout.tsx
    │   │   ├── loading.tsx
    │   │   ├── globals.css
    │   │   ├── page.tsx               # Home / live matches overview
    │   │   ├── login/page.tsx
    │   │   ├── signup/page.tsx        # Fan-only signup
    │   │   ├── matches/page.tsx
    │   │   ├── matches/[id]/page.tsx  # Full Match Centre (single WS hub)
    │   │   ├── predictions/page.tsx
    │   │   ├── leaderboard/page.tsx
    │   │   ├── chat/page.tsx
    │   │   ├── ask/page.tsx
    │   │   ├── profile/page.tsx
    │   │   └── admin/page.tsx         # Admin simulator & status dashboard
    │   ├── components/
    │   │   ├── layout/ (Navbar, Footer)
    │   │   ├── match/ (LiveScoreboard, LiveBallFeed, CommentaryPanel, ChatPanel, PredictionPanel, LeaderboardPanel, AskMatchPanel)
    │   │   └── common/ (Loader, StatusBadge, ErrorBanner)
    │   ├── hooks/
    │   │   ├── useAuth.ts             # Zustand store
    │   │   └── useMatchWebSocket.ts   # Single WS + replay + backoff
    │   ├── lib/
    │   │   └── api.ts                 # Axios client + typed API helpers
    │   └── types/
    │       └── index.ts
```

---

## 5. Non-Negotiable Quality & Security Rules

1. **Zero hardcoded secrets** — `SECRET_KEY` required via env (`>=32` non-placeholder in `production`).
2. **No deprecation warnings** — SQLAlchemy 2.0 `DeclarativeBase`, Pydantic v2 `ConfigDict` / `@field_validator`, timezone-aware UTC datetimes (`datetime.now(timezone.utc)`).
3. **Database as single source of truth** — frontend never calculates runs, overs, run rates, or prediction points.
4. **Never delay live ball delivery** — AI commentary runs asynchronously after commit; chat moderation runs with bounded timeout and fallback; scoring never depends on Gemini uptime.
5. **No fake data** — every UI view renders real persisted backend data (with clear empty, loading, and error states).
6. **Exact API contracts** — every Round 2 endpoint and JSON payload matches `API_DOCUMENTATION.md`.
7. **Phase-gated workflow** — tests run after every phase, errors fixed before moving on, and user approval requested before starting each major phase.

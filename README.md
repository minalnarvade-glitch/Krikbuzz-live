# Krikbuzz Live

> **Every Ball. Every Fan. Every Moment.**

Real-time cricket platform built for the **India AI Open — Full Stack Developer Round 2** challenge.

## Architecture Overview

```text
Browser (Next.js 16.5.3 App Router, TypeScript, Tailwind, Zustand, Recharts)
   ├── REST  (JSON + Bearer JWT)  ──► FastAPI Backend (:8000)
   └── WS    (/ws?matchId=&since=) ──► FastAPI WebSocket Manager (zero-gap replay)
                                          ├── SQLAlchemy 2.0 Async ──► PostgreSQL 18.6 (local) / 16 (Docker)
                                          ├── Demo Match Simulator (advisory lock)
                                          ├── Optional Redis Pub/Sub Bridge (requires real Redis)
                                          └── Gemini API (optional, cooldown + deterministic fallback)
```

## Technology Stack
- **Backend:** Python 3.12+ (locally run on `3.13.5`), FastAPI, SQLAlchemy 2.0 Async, Pydantic v2, **PostgreSQL `18.6`** (locally verified on `krikbuzz_demo` & `krikbuzz_test`; Docker Compose targets `postgres:16-alpine`), Alembic (`0005_innings_summary`), bcrypt, HS256 JWT, native WebSockets, httpx
- **Frontend:** **Next.js `16.5.3`** (Turbopack), React 18 (`18.3.1`), TypeScript (`strict`), Tailwind CSS, Zustand, Framer Motion, React Hook Form + Zod (`4.6.7`) + `@hookform/resolvers` (`7.0.29`), Recharts (`2.15.4`), Vitest + React Testing Library
- **Containerization:** Docker Compose (`postgres:16-alpine`, FastAPI non-root image, Next.js standalone non-root image) — *configuration present; not executed on this Windows 11 Home host.*

## Prerequisites
- **Option A (Docker Compose):** Docker Desktop with Compose v2 (`postgres:16-alpine` target)
- **Option B (Local — verified here):** Python 3.12+, Node.js 20+, PostgreSQL (`18.6` verified locally; `16+` compatible)

## Environment Setup
Never commit `.env` or `.env.local`. Only edit your local copies:

```powershell
Copy-Item D:\K\.env.example D:\K\.env
Copy-Item D:\K\frontend\.env.local.example D:\K\frontend\.env.local
```

Generate a strong `SECRET_KEY`:
```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

## Option A: Start Everything with Docker Compose

```powershell
cd D:\K
docker compose up --build
```

Services & ports:
- **PostgreSQL 16:** `localhost:5432` (persistent volume `postgres_data`, healthcheck via `pg_isready`)
- **Backend API:** `http://localhost:8000` (runs `alembic upgrade head` + `python -m db.seed` on startup; healthcheck `GET /api/health`)
- **Frontend UI:** `http://localhost:3000`

Stop cleanly (preserving database volume):
```powershell
docker compose down
```

## Option B: Local Startup (Windows PowerShell)

### Backend
```powershell
cd D:\K\backend
.\venv\Scripts\python.exe -m alembic upgrade head
.\venv\Scripts\python.exe -m db.seed
.\venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```

### Frontend
```powershell
cd D:\K\frontend
npm install
npm run dev
```

Open `http://localhost:3000` (API docs at `http://localhost:8000/docs`).

## Admin Account Setup
Set `ADMIN_EMAIL` and a strong `ADMIN_PASSWORD` in `D:\K\.env` and run:
```powershell
cd D:\K\backend
.\venv\Scripts\python.exe -m db.seed
```
Public signup (`POST /api/auth/signup`) **always** creates a `fan` account and ignores any client-supplied role field.

## Testing & Verification Commands

### Backend (full suite incl. live PostgreSQL test DB, WS 50-client load, Redis G1, and Innings Summary G2)
```powershell
cd D:\K\backend
.\venv\Scripts\python.exe -m pytest -v -s
```

### Targeted new enhancement tests
```powershell
cd D:\K\backend
.\venv\Scripts\python.exe -m pytest tests\test_ws_load_50_clients.py tests\test_redis_scaling_g1.py tests\test_innings_summary_g2.py -v -s
```

### Frontend
```powershell
cd D:\K\frontend
npm run lint
npm run typecheck
npm test
npm run build
npm audit --omit=dev
```

## API & WebSocket Overview
- `GET /api/health` → `{"status":"ok"}`
- `POST /api/auth/signup`, `POST /api/auth/login`, `GET /api/auth/me`
- `GET /api/matches`, `GET /api/matches/{match_ref}`, `GET /api/matches/{match_ref}/balls?since={seq}`
- `POST /api/matches/{match_ref}/simulate` *(admin only)*
- `POST /api/matches/{match_ref}/predictions`, `GET /api/matches/{match_ref}/predictions/status`, `GET /api/matches/{match_ref}/leaderboard`
- `POST /api/matches/{match_ref}/chat`, `GET /api/matches/{match_ref}/chat`
- `GET /api/matches/{match_ref}/commentary`, `GET /api/matches/{match_ref}/innings-summary?innings=`, `POST /api/matches/{match_ref}/ask`
- `GET /api/matches/{match_ref}/players/stats`, `GET /api/matches/{match_ref}/analytics`, `GET /api/matches/{match_ref}/win-probability`
- **Real CricketData Matches (`/api/live/*`):**
  - `GET /api/live/status`
  - `GET /api/live/matches?status={all|live|upcoming|completed}&offset=0&limit=50`
  - `GET /api/live/matches/{external_id}`, `GET /api/live/matches/{external_id}/scorecard`
  - `GET /api/live/matches/{external_id}/commentary`, `GET /api/live/matches/{external_id}/analytics`, `GET /api/live/matches/{external_id}/summary`
  - `GET/POST /api/live/matches/{external_id}/predictions`, `GET /api/live/matches/{external_id}/leaderboard`, `GET /api/live/leaderboard`
  - `GET/POST /api/live/matches/{external_id}/votes`, `GET/POST /api/live/matches/{external_id}/chat`, `POST /api/live/matches/{external_id}/ask`
- WebSockets:
  - Demo / simulated matches: `ws://localhost:8000/ws?matchId={match_ref}&since={seq}` (`ball`, `commentary`, `chat_message`, `leaderboard_update`, `analytics_update`, `innings_summary`)
  - Real match isolated rooms: `ws://localhost:8000/ws/live?externalId={external_id}&provider=cricketdata` (`chat_message`, `vote_update`, `commentary_update`)

## Optional Enhancements (G1, G2 & Bonus A/B/C)
- **G1 — Optional Redis Pub/Sub WebSocket Scaling:**
  - Single-instance in-memory mode is the default when `REDIS_URL` is unset (no Redis required).
  - To run **2 FastAPI instances** behind a load balancer sharing live WebSocket events:
    ```powershell
    # Start Redis (e.g., docker run -p 6379:6379 redis:7-alpine)
    $env:REDIS_URL="redis://localhost:6379/0"
    # Terminal 1 (instance A):
    cd D:\K\backend; .\venv\Scripts\python.exe -m uvicorn main:app --port 8000
    # Terminal 2 (instance B):
    cd D:\K\backend; .\venv\Scripts\python.exe -m uvicorn main:app --port 8001
    ```
  - Implementation: `backend/services/redis_pubsub.py` (`RedisWebSocketBridge` prevents echo duplication via per-instance origin ID and fails gracefully if Redis disconnects).
- **G2 — AI Innings Summary (3 Verified Highlights):**
  - Strictly separate from `ball_commentary` (table `innings_summaries`, Alembic migration `0005_innings_summary`).
  - Idempotent per `(match_id, innings)` (`UniqueConstraint`). Triggered post-commit when an innings finishes; broadcasts `{"type": "innings_summary", "summary": ...}` and serves `GET /api/matches/{match_ref}/innings-summary`.
  - Uses Gemini (`gemini-3.8-flash` via shared `gemini_guard` + `x-goog-api-key`) with guaranteed deterministic 3-highlight fallback.
- **Bonus A — Opt-in Wicket Push Notifications:** Browser `Notification` API toggle in the Match Centre header (`useWicketNotifications.ts`), deduplicated by `${matchId}:${seq}`, respects permission state and `localStorage`.
- **Bonus B — Offline PWA:** `frontend/public/manifest.json`, `frontend/public/sw.js` (app shell only; never caches secrets or API payloads), and `PwaStatusBar.tsx` showing the last verified scorecard snapshot labeled **`OFFLINE • Showing cached snapshot (not live)`**.
- **Bonus C — Voice Ask the Match:** Optional `SpeechRecognition` / `webkitSpeechRecognition` mic button in `AskMatchPanel.tsx` converting speech into a grounded text query for the existing Ask the Match endpoint, with graceful fallback when unsupported.

## AI Configuration & Fallback Behavior
Set `GEMINI_API_KEY` and optional `GEMINI_MODEL` / timeout variables in `.env`. When `GEMINI_API_KEY` is unset, times out, or returns invalid/ungrounded output:
- **Moderation:** deterministic rule-based filter (preserves cricket slang, rejects abuse/PII/spam with HTTP `422`).
- **Commentary:** varied deterministic event-grounded cricket commentary.
- **Ask the Match:** direct parameterized-DB grounded answers and honest refusals.
- **Win Probability:** deterministic logistic heuristic (does not use Gemini; labeled as an estimate).

## Known Limitations & Current Environment Notes
- **Frontend token storage:** JWT is currently stored in `localStorage` (`krikbuzz_auth_v1`) because the backend returns Bearer tokens in JSON. Upgrade path to `HttpOnly; Secure; SameSite=Lax` cookies is documented in [frontend/README.md](./frontend/README.md).
- **Gemini live generation:** Configured to `gemini-3.8-flash` (`x-goog-api-key` header auth + shared exponential cooldown). When Gemini returns `429`, `503`, or times out, all callers safely use grounded deterministic fallbacks without blocking scoring or WebSocket delivery.
- **CricketData quota:** Lifetime Free plan daily quota (`100 hits/day`, soft limit `85`, reserve `10`) is currently exhausted; cached real fixtures remain available with clear `CACHED • QUOTA LIMIT` badges and `Last updated:` timestamps.
- **Redis live server:** G1 two-instance pub/sub scaling is implemented and verified with automated in-memory fake-Redis tests (`test_redis_scaling_g1.py`). No live Redis server is installed on this Windows host, and the `redis` Python package must be installed for real multi-instance deployments (`pip install redis`).
- **50-client WebSocket load test scope:** `test_ws_load_50_clients.py` benchmarks 50 concurrent in-process async clients against `MatchWebSocketManager`; it is **not** a public multi-process deployment benchmark.
- **PostgreSQL & Docker:** Local verification runs against **PostgreSQL `18.6`** (`krikbuzz_demo` / isolated `krikbuzz_test`); Docker Desktop (`postgres:16-alpine` target) is not usable on this Windows Home host.
- **Production readiness note:** Do not treat this local verification as full public production certification without deploying a real Redis instance, verifying live Gemini SLA/quota, running behind HTTPS, and considering `HttpOnly` cookie session storage.
- **Production dependency audit:** `npm audit --omit=dev` reports **0 vulnerabilities** on `next@16.5.3` + `zod@4.6.7` + `@hookform/resolvers@7.0.29`. Full `npm audit` reports dev/test-only findings (`vitest@2.x` / `vite@5.x` / `jsdom`).
- **React 18 deprecation warning:** Next.js 16 builds cleanly with React 18.3.1, with a deprecation notice that React 18 support will be removed in Next.js 17.

## Troubleshooting
- **CORS blocked:** Ensure `ALLOWED_ORIGINS` includes your frontend URL (default `http://localhost:3000,http://127.0.0.1:3000`).
- **Backend fails on startup with `SECRET_KEY` error:** Set a non-placeholder random string of ≥32 chars in `D:\K\.env`.
- **PostgreSQL connection refused:** Verify PostgreSQL 16 (or Docker `db` service) is running and credentials in `DATABASE_URL` match.

## Additional Docs
- [DEMO_GUIDE.md](./DEMO_GUIDE.md)
- [ARCHITECTURE.md](./ARCHITECTURE.md)
- [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md)
- [API_DOCUMENTATION.md](./API_DOCUMENTATION.md)
- [IMPLEMENTATION_PROGRESS.md](./IMPLEMENTATION_PROGRESS.md)
- [frontend/README.md](./frontend/README.md)

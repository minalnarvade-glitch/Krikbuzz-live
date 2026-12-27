# DEVELOPMENT ROADMAP — KRIKBUZZ LIVE

> **Workspace:** `D:\K` (Greenfield Build)
> **Rule:** One phase at a time → write tests → run & fix errors → update progress → ask user approval before next major phase.

---

## Phase Overview

| Phase | Title | Deliverables | Exit Criteria / Tests | Status |
|---|---|---|---|---|
| **0** | **Planning & Architecture** | `PROJECT_PLAN.md`, `ARCHITECTURE.md`, `DATABASE_SCHEMA.md`, `API_DOCUMENTATION.md`, `DEVELOPMENT_ROADMAP.md` | All 5 docs reviewed & approved by user | ✅ Complete (Awaiting Approval) |
| **1** | **Backend Foundation, DB, Migrations & Auth** | `backend/` scaffold, `core/config.py`, `core/security.py`, SQLAlchemy 2.0 `models.py`, Alembic `0001_initial_schema.py`, `db/seed.py`, `GET /api/health`, `POST /api/auth/signup`, `POST /api/auth/login`, `GET /api/auth/me`, `.env.example`, `.gitignore` | `test_auth_health.py`: health, fan signup, role-escalation block, duplicate email, email login, wrong password, JWT validation, missing `SECRET_KEY` fail-safe | ⬜ Pending Approval |
| **2** | **Scoring Engine & Continuous Demo Simulator** | `scoring_engine.py`, `scorecard.py`, `simulator.py`, `GET /api/matches`, `GET /api/matches/{ref}`, admin-only `POST /api/matches/{ref}/simulate`, lifespan wiring w/ PG advisory lock | `test_scoring_simulator.py`: demo match idempotency, strict `seq`, legal/illegal balls, extras, non-striker run-out, FOW, duplicate `event_id`, run rate, innings transition, rollover, simulate RBAC | ⬜ Pending |
| **3** | **Realtime WebSocket & Missed-Ball Replay** | `ws_manager.py`, `GET /api/matches/{ref}/balls?since=`, `WS /ws?matchId=&since=` (subscribe-before-replay buffering, bounded queue, monotonic dedup), post-commit broadcast | `test_ws_replay.py`: replay filtering/ordering, empty replay, bad params, dual live clients, replay/live race safety, reconnect recovery, broken client & match isolation | ⬜ Pending |
| **4** | **Fan Predictions & Live Leaderboard** | `predictions.py`, `POST /api/matches/{ref}/predictions`, `GET /api/matches/{ref}/predictions/status`, `GET /api/matches/{ref}/leaderboard`, auto-scoring hook & WS `leaderboard_update` | `test_predictions.py`: fan-only RBAC, duplicate `409`, lock on wide/no-ball, extras included in actual runs, `10`/`3`/`0` pts, idempotent scoring, incomplete final over, no emails exposed | ⬜ Pending |
| **5** | **Realtime Fan Chat & AI Moderation** | `chat.py`, `moderation.py`, `SlidingWindowRateLimiter` (`5/10s`), `POST /api/matches/{ref}/chat`, `GET /api/matches/{ref}/chat` cursor pagination, post-commit WS `chat_message` | `test_chat_moderation.py`: fan-only RBAC, trim/length checks, cricket idioms allowed, abuse/threat/PII rejected `422`, Gemini timeout fallback, `5` ok / `6th` → `429`, per-user isolation, history pagination | ⬜ Pending |
| **6** | **Async AI Ball Commentary & Ask the Match** | `commentary.py` (fire-and-forget post-commit task, fact validator, fallback), `GET /api/matches/{ref}/commentary`, WS `commentary`, `ask_match.py` (DB-first + numeric guard), `POST /api/matches/{ref}/ask` | `test_ai_features.py`: non-blocking trigger, dedup, hallucinated six/wicket rejected, timeout fallback, API filters, all Ask intents, unknown player/unsupported refusal, prompt-injection block, numeric hallucination guard | ⬜ Pending |
| **7** | **Frontend Foundation & Auth Pages** | Next.js 14 + TS + Tailwind + Zustand + Framer Motion scaffold, `favicon.svg`, `Navbar`, `Footer`, `Loader`, `useAuth`, `api.ts`, `useMatchWebSocket`, Home, Login, Fan-only Signup, Profile | `npx tsc --noEmit` + `npm run build` exit 0; clean fan signup & login flows | ⬜ Pending |
| **8** | **Frontend Match Centre & Feature Pages** | `/matches`, `/matches/[id]` (single WS hub + `LiveScoreboard`, `LiveBallFeed`, `CommentaryPanel`, `ChatPanel`, `PredictionPanel`, `LeaderboardPanel`, `AskMatchPanel`), `/predictions`, `/leaderboard`, `/chat`, `/ask`, `/admin` | `npx tsc --noEmit`, `npm run build`, live browser verification (desktop + `390x844` mobile, `0` console errors, live ball/commentary updates, reconnect replay) | ⬜ Pending |
| **9** | **Docker, Security Hardening & Final Docs** | `backend/Dockerfile`, `frontend/Dockerfile` (`output: 'standalone'`, non-root, health checks), `.dockerignore` files, `docker-compose.yml`, final `README.md` with AI usage log & demo guide | Full backend test suite green, frontend prod build green, clean repo audit (no secrets, no unused vars) | ⬜ Pending |

---

## Testing Policy
- **Isolated test DB per pytest suite** — never touches the live PostgreSQL database.
- **Mock only external boundaries** (Gemini HTTP calls) — never mock core scoring, replay, locking, or rate-limit logic.
- **Zero deprecation warnings target** — use SQLAlchemy 2.0 `DeclarativeBase`, Pydantic v2, and timezone-aware UTC datetimes from Phase 1.

## Approval Gate
Ready to begin **Phase 1: Backend Foundation, Database, Migrations & Auth** in `D:\K` upon your confirmation.

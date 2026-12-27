# IMPLEMENTATION PROGRESS — KRIKBUZZ LIVE (`D:\K`)

> **Tagline:** Every Ball. Every Fan. Every Moment.
> **Challenge:** India AI Open — Full Stack Developer Round 2
> **Last Updated:** 2026-12-27

---

## Completed Phases

### Phase 0 — Planning & Architecture ✅
- Created all 5 planning documents:
  - `PROJECT_PLAN.md`
  - `ARCHITECTURE.md`
  - `DATABASE_SCHEMA.md` (fixed table count discrepancy: `10` → `12` tables)
  - `API_DOCUMENTATION.md`
  - `DEVELOPMENT_ROADMAP.md`

### Phase 1 — Backend Foundation, Database, Migrations & Authentication ✅
- **Environment & Repo Hygiene:**
  - `.gitignore` (excludes `.env`, `.env.*` except `.env.example`, `venv/`, `.venv/`, DB dumps, `*.pem`/`*.key`, caches, `node_modules/`, `.next/`)
  - `.env.example` (safe placeholders only; zero hardcoded secrets)
- **Backend Core (`D:\K\backend\`):**
  - `requirements.txt` (minimal, clean — no unused dependencies)
  - `core/config.py` (env-only `SECRET_KEY`, auto-converting `DATABASE_URL` / `ASYNC_DATABASE_URL`, production secret strength check, CORS origins)
  - `core/security.py` (direct `bcrypt` 12 rounds with UTF-8 72-byte safe truncation + HS256 JWT with timezone-aware UTC expiry)
  - `db/models.py` (SQLAlchemy 2.0 `DeclarativeBase` + `Mapped[]`, all 12 tables with enums, unique/check constraints, and indexes)
  - `db/session.py` (lazy async engine with connection pool & clean `dispose_engine()`)
  - `db/seed.py` (idempotent env-only admin account seeder)
  - `schemas/auth.py` (Pydantic v2 `ConfigDict`, `@field_validator`, email normalization, extra fields ignored)
  - `api/deps.py` (`HTTPBearer(auto_error=False)`, `get_current_user`, `get_current_fan`, `get_current_admin`)
  - `api/health.py` (`GET /api/health` → `{"status": "ok"}`, `GET /api/health/db`)
  - `api/auth.py` (`POST /api/auth/signup` always creating `fan`, `POST /api/auth/login` case-insensitive email lookup, `GET /api/auth/me`, `/fan-check`, `/admin-check`)
  - `main.py` (lifespan security validation & clean shutdown, CORS, security headers, safe `500` JSON handler)
- **Alembic Migrations:**
  - `alembic.ini` (empty `sqlalchemy.url`), `alembic/env.py` (loads `DATABASE_URL` dynamically), `alembic/script.py.mako`
  - `alembic/versions/0001_initial_schema.py` (creates/drops all 12 tables cleanly)
- **Tests & Verification:**
  - `pytest.ini` (`asyncio_mode = auto`, `asyncio_default_fixture_loop_scope = function`)
  - `tests/test_auth_health.py` — **17/17 passed in 10.13s** (covers health exact contract, security headers, fan signup, role-escalation block, duplicate email, validation errors, email login, wrong password, fan/admin RBAC, invalid JWT, `SECRET_KEY` fail-safe, UTF-8 >72-byte password hashing, and Alembic `upgrade head` / `downgrade base` across all 12 tables).
  - Live `uvicorn` smoke test verified (`GET /api/health` → `{"status":"ok"}`).

### Phase 2 — Cricket Scoring Engine, Ball Persistence & Continuous Demo Simulator ✅
- **`services/scorecard.py`:** Derived authoritative scorecard, legal-ball overs, run rate, extras breakdown, batter/bowler figures (run-out attribution, no bat/bowler runs on byes/leg-byes), fall of wickets ordered by `sequence_number`, `serialize_ball_event()`, and indexed `get_balls_since()`.
- **`services/scoring_engine.py`:** Canonical `record_ball_event()` with input validation, `SELECT ... FOR UPDATE` row locks, UUID `event_id` idempotency, monotonic per-match `sequence_number`, server-enforced min extras, ICC free-hit carry-forward, strike rotation on odd runs & over completion, non-striker run-out handling, innings/match transitions, and transaction rollback safety.
- **`services/simulator.py`:** `resolve_match()`, idempotent `ensure_demo_match()` (`slug="demo"`, two 11-player teams), `generate_next_demo_ball()` (archives completed matches to `demo-archive-<id>-<ts>` preserving history and restarts with swapped batting order), and `DemoSimulatorManager` (`asyncio.Lock` + PostgreSQL `pg_try_advisory_lock(733142001)`).
- **`api/matches.py`:** `GET /api/matches`, `GET /api/matches/{match_ref}`, `GET /api/matches/{match_ref}/balls?since={seq}`, admin-only `POST /api/matches/{match_ref}/simulate`.
- **`main.py`:** Registered `matches_router` and wired `demo_simulator` start/stop into FastAPI `lifespan` (respecting `DEMO_SIMULATOR_ENABLED`).
- **Tests (`tests/test_auth_health.py` + `tests/test_scoring_simulator.py`):** **22/22 passed in 30.78s** (isolated in-memory SQLite; PostgreSQL 16 not yet tested because `D:\K\.env` does not exist yet).

### Phase 3 — Realtime WebSocket & Missed-Ball Replay ✅
- **`services/ws_manager.py`:** Per-match `MatchWebSocketManager` with bounded per-client `asyncio.Queue(maxsize=256)`, non-blocking `put_nowait()` fan-out, slow-client eviction (code `1013`), monotonic `seq > last_sent_seq` deduplication, and clean `unsubscribe()`.
- **`api/ws.py`:** Exact `/ws?matchId=<id>&since=<seq>` endpoint (supports `"demo"` slug and integer IDs; closes invalid params/unknown match with `1008`). Implements subscribe-before-replay protocol, drains buffered live events with dedup, handles `ping`/`pong`, and cleans up tasks/subscribers in `finally`.
- **`services/scoring_engine.py` & `main.py`:** Post-commit `await db.refresh(ball)` + canonical `type: "ball"` broadcast (never on duplicate `event_id` or rolled-back transactions); registered `ws_router`.
- **Tests (`tests/test_ws_replay.py`):** **6/6 passed**; combined Phase 1–3 suite: **`28 passed in 25.17s`** (including subscribe/replay race barrier test). Isolated SQLite only — PostgreSQL 16 verification awaits `D:\K\.env`.

### Phase 4 — Fan Predictions & Live Leaderboard ✅
- **No migration needed:** reused existing `predictions` table (`UNIQUE(match_id, user_id, innings, over_number)`).
- **`api/deps.py`:** Added `get_optional_user`.
- **`services/predictions.py`:** Bucket scoring (`0-5`, `6-10`, `11+` → `10` exact / `3` adjacent / `0` miss), lock on ANY recorded delivery (including wide/no-ball), concurrent duplicate safety (`409`), idempotent `score_over_predictions()` (`with_for_update()`), privacy-safe `get_over_prediction_state()`, deterministic `get_match_leaderboard()` (`rank`, `name`, `points`, `correct`, `adjacent`, `total_predictions`; zero emails).
- **`api/matches.py`:** `POST /api/matches/{match_ref}/predictions` (fan-only, `201`), `GET /api/matches/{match_ref}/predictions/status`, `GET /api/matches/{match_ref}/leaderboard`.
- **`services/scoring_engine.py`:** Auto-scores on over/innings completion strictly post-commit and broadcasts `type: "leaderboard_update"` with the fresh leaderboard payload (only when rows were newly scored — zero duplicates).
- **Tests (`tests/test_predictions.py`):** **3/3 suites passed**; combined Phase 1–4 suite: **`31 passed in 35.16s`**. Isolated SQLite only — PostgreSQL 16 awaits `D:\K\.env`.

### Phase 5 — Realtime Fan Chat & AI Moderation ✅
- **No migration needed:** reused existing `chat_messages` table.
- **`services/moderation.py`:** Deterministic hard-block pre-check (threats, hate speech, sexual harassment, harassment, profanity, PII, spam) preserving cricket slang (`"killer yorker"`, `"kill the chase"`, `"dead ball"`), plus optional Gemini REST JSON classification (`GEMINI_API_KEY`, `GEMINI_MODEL`, timeout `4.0s`) with automatic fallback on timeout/error/unparseable output.
- **`services/chat.py`:** Async-safe global per-user `SlidingWindowRateLimiter` (**5 msgs / 10s** → HTTP `429` + `Retry-After`), trims/validates `1..500` chars, persists **approved** messages only, cursor-paginated `get_chat_history()` (`limit`, `before`).
- **`api/matches.py`:** `POST /api/matches/{match_ref}/chat` (authenticated users via JWT, never trusts client sender fields, broadcasts `{"type": "chat_message", "message": {"id", "user_name", "name", "text", "created_at"}}` post-commit) and `GET /api/matches/{match_ref}/chat`.
- **Tests (`tests/test_chat_moderation.py`):** **3/3 suites passed**; combined Phase 1–5 suite: **`34 passed in 44.51s`**. Isolated SQLite only — PostgreSQL 16 awaits `D:\K\.env`.

### Phase 6 — Async AI Ball Commentary & Ask the Match ✅
- **No migration needed:** reused existing `ball_commentary` table (`UNIQUE(ball_event_id)`).
- **`services/commentary.py`:** Triggered strictly after `BallEvent` commit & WS `ball` broadcast via fire-and-forget `schedule_ball_commentary()` (independent DB session, strong task refs drained on `main.py` shutdown). Gemini REST API (`GEMINI_API_KEY`, `GEMINI_MODEL`, `AI_COMMENTARY_ENABLED`, `AI_COMMENTARY_TIMEOUT_SECONDS`) + grounding validator (rejects hallucinated six/four/wicket or offensive text) + sequence-varied deterministic fallback. Broadcasts `type: "commentary"` post-commit.
- **`services/ask_match.py`:** Database-first pipeline using parameterized SQLAlchemy queries & `compute_scorecard()` supporting score, wickets, overs, run rate, recent balls, previous over, boundaries, top scorer/wicket-taker, current batters/bowler, and specific player stats. Optional Gemini phrasing polish (`AI_ASK_ENABLED`, `AI_ASK_TIMEOUT_SECONDS`) must pass numeric-token grounding check. Prompt-injection guard & strict refusal on unsupported/empty questions.
- **`api/matches.py` & `main.py`:** Added `GET /api/matches/{match_ref}/commentary` and authenticated `POST /api/matches/{match_ref}/ask`; drained commentary tasks cleanly on shutdown.
- **Tests (`tests/test_ai_features.py`):** **3/3 suites passed**; combined Phase 1–6 suite: **`37 passed in 43.70s`** (Gemini mocked; live Gemini API not tested; SQLite only until `D:\K\.env` is configured).

### Phase 6.5 — Advanced Cricket Analytics & Fan Insights ✅
- **No migration needed:** derived strictly from immutable `ball_events` rows (single source of truth; no duplicate stats tables).
- **`services/analytics.py`:**
  - `get_match_player_stats()` — derives batter figures (`runs`, `balls`, `fours`, `sixes`, `strike_rate`, dismissal status, `is_batting`, `is_on_strike`) and bowler figures (`legal_balls`, `overs`, `runs_conceded`, `wickets` excluding run-outs, `economy`, `maidens`, `wides`, `no_balls`) from `compute_scorecard()` + `MatchProgress`.
  - `get_match_analytics()` — over-by-over runs/wickets/legal balls/cumulative score/run rate/boundaries, scaled powerplay summary (`min(6, overs)` for ≥10-over games, `max(1, overs // 3)` for shorter games), boundaries, extras breakdown (`wides`, `no_balls`, `byes`, `leg_byes`), fall of wickets, CRR, and chase RRR.
  - `calculate_win_probability()` — deterministic non-Gemini logistic heuristic (`method: "heuristic"`, `is_estimate: true`). Honestly returns `available: false` (`null` probabilities) during innings 1, innings break, or missing target; exact `100.0/0.0` (or `50.0/50.0` tie) when completed; probabilities sum to `100.0` during live chase.
  - `build_compact_analytics_update()` — compact `type: "analytics_update"` WebSocket summary + win probability.
- **`api/matches.py`:** Added `GET /api/matches/{match_ref}/players/stats?innings={1|2}`, `GET /api/matches/{match_ref}/analytics`, and `GET /api/matches/{match_ref}/win-probability` (all supporting `"demo"` slug and integer IDs).
- **`services/scoring_engine.py`:** Broadcasts compact `analytics_update` strictly after commit and ball broadcast (wrapped in `try/except`, never fires on duplicate `event_id` or rollback, never blocks scoring).
- **Tests (`tests/test_analytics.py` + `tests/test_ws_replay.py` filter update):**
  - Updated `tests/test_ws_replay.py` to filter `type == "ball"` events (since live commits now also emit `analytics_update`).
  - Fixed `test_analytics.py::test_player_stats_analytics_extras_runout_and_ws` to supply the replacement batter/bowler after over-end rotation cleared the run-out slot.
  - Complete Phase 1–6.5 suite: **`40 passed, 49 warnings in 39.75s`** (upstream `starlette`/`python-jose` warnings only; SQLite only — PostgreSQL 16 verification awaits `D:\K\.env`; heuristic win probability is not historically calibrated; live Gemini API not tested).

### Phase 7 — Frontend Foundation, Authentication & Matches Landing (`D:\K\frontend\`) ✅
- **Stack:** Next.js `14.2.28` App Router, React `18.3.1`, TypeScript (`strict: true`, `noUncheckedIndexedAccess: true`), Tailwind CSS `3.4`, Zustand `5`, Framer Motion `11`, React Hook Form + Zod, Lucide icons, Vitest `2.1.9` + React Testing Library.
- **Core architecture (`D:\K\frontend\src\`):**
  - `types/api.ts` — Verified against backend Pydantic/FastAPI responses (`UserPublic`, `AuthResponse`, `MatchSummary`, `TeamSummary`).
  - `services/apiClient.ts` — Centralized fetch wrapper using `NEXT_PUBLIC_API_BASE_URL` (default `http://localhost:8000`), attaches `Authorization: Bearer <token>`, parses FastAPI `401/403/404/409/422/429/500` + field errors + network failures.
  - `services/authService.ts` (`POST /api/auth/signup`, `POST /api/auth/login`, `GET /api/auth/me`) & `services/matchesService.ts` (`GET /api/matches`).
  - `store/authStore.ts` (Zustand + `localStorage` key `krikbuzz_auth_v1` — explicitly documented as not equivalent to HttpOnly cookies) & `store/toastStore.ts`.
  - `components/ui/`: `Button`, `Input`, `Card`, `PageContainer`, `States` (`LoadingState`, `ErrorState`, `EmptyState`), `ToastProvider`.
  - `components/layout/`: `Header` (responsive mobile menu), `Navigation`, `Footer`.
  - `components/auth/`: `AuthProvider` (hydrates + verifies `/api/auth/me`), `ProtectedRoute`, `LoginForm`, `SignupForm` (fan-only, no role selector, password visibility toggles).
  - `components/matches/`: `MatchCard`, `MatchesView` (loading, error+retry, empty, and real cards linking to `/matches/[public_id]`).
- **Pages:** `/` (homepage, no fabricated scores/fixtures), `/login`, `/signup`, `/matches` (protected), `/matches/[id]` (Phase 8 placeholder shell).
- **Docs & config:** `frontend/.env.local.example`, `frontend/README.md`, root `README.md`, `frontend/public/favicon.svg`; `.gitignore` updated with `!.env.local.example`.
- **Verification:**
  - `npm run lint` — **passed (`0` warnings/errors)**
  - `npm run typecheck` (`tsc --noEmit`) — **passed (`0` errors)**
  - `npm test` (Vitest + RTL) — **3/3 files, 20/20 tests passed**
  - `npm run build` (`next build`) — **passed (`0` errors; 7 routes built)**
  - Backend Phase 1–6.5 regression (`pytest -q`) — **`40 passed, 49 warnings in 74.22s`**
- **Known Phase 7 notes:**
  - `npm install` reported a security advisory on `next@14.2.28` (`15 vulnerabilities` across transitive/framework packages) — upgrade to a patched Next.js release in Phase 9 hardening before public deployment.
  - Auth token uses `localStorage` because backend returns Bearer JWT in JSON body; `HttpOnly` cookie upgrade steps are documented in `frontend/README.md`.

### Phase 8 — Live Match Centre & Real-Time Dashboard (`D:\K\frontend\`) ✅
- **Installed:** `recharts@^2.15.0` (installed `2.15.4` for React 18 compatibility).
- **Zero backend modifications:** all payloads verified directly against FastAPI/service source code.
- **Core real-time layer:**
  - `src/lib/config.ts` — added `getWsUrl(matchRef, since)` (optional `NEXT_PUBLIC_WS_BASE_URL` override).
  - `src/types/match.ts` — strict types for `MatchDetail`, `BallEventPayload`, `PredictionStatusResponse`, `LeaderboardEntry`, `ChatMessageItem`, `CommentaryItem`, `AskMatchResponse`, `PlayerStatsResponse`, `MatchAnalyticsResponse`, `WinProbabilityResponse`, and all 5 WS event types.
  - `src/services/matchCentreService.ts` — typed clients for `GET /matches/{ref}`, `/balls?since=`, `/predictions/status`, `POST /predictions`, `GET /leaderboard`, `GET/POST /chat`, `GET /commentary`, `POST /ask`, `GET /players/stats`, `GET /analytics`, `GET /win-probability`, and admin `POST /simulate`.
  - `src/store/matchStore.ts` — Zustand store with `seq`-based ball deduplication & sorting, `ball_event_id`-based commentary deduplication, `id`-based chat deduplication, leaderboard/analytics/win-probability state, and session Ask Match history.
  - `src/hooks/useMatchWebSocket.ts` — single match-level `/ws?matchId=<id>&since=<seq>` socket with ping heartbeat, exponential backoff reconnect (`1s → 15s` max) using latest ball `seq`, malformed-frame safety, and clean unmount teardown.
- **Components (`src/components/match/`):**
  - `MatchHeader.tsx` (teams, abbreviations, score/wickets/overs, target, CRR/RRR, `LIVE`/`RECONNECTING`/`DISCONNECTED` badge, admin-only simulator control)
  - `ScorecardPanel.tsx` (active striker/non-striker/bowler highlights, batters, bowlers, extras, fall of wickets)
  - `BallFeedPanel.tsx` (current over strip + highlighted latest delivery, distinct `4`/`6`/`W`/`WD`/`NB`/`B`/`LB` chips)
  - `PredictionsPanel.tsx` (`0-5`/`6-10`/`11+`, server-authoritative `OPEN`/`LOCKED`/`COMPLETED`/`SCORED`, user pick & points, duplicate `409` handling, live leaderboard)
  - `ChatPanel.tsx` (history + `Load older`, JWT send, `422` moderation & `429` rate-limit feedback, WS deduplication)
  - `CommentaryPanel.tsx` (chronological AI commentary linked to ball `seq`, latest highlight, honest empty state)
  - `AskMatchPanel.tsx` (authenticated Q&A, quick prompts, session history, grounded/refusal styling)
  - `WinProbabilityCard.tsx` (heuristic percentage bar, unavailable first-innings state, explicit disclaimer label)
  - `AnalyticsPanel.tsx` (Recharts over-by-over `BarChart` + cumulative `LineChart`, powerplay, boundaries, extras, batter & bowler tables, fall of wickets)
  - `MatchCentreView.tsx` (single WS hub + parallel REST hydration + desktop broadcast layout + mobile tab bar)
- **Updated route:** `src/app/matches/[id]/page.tsx` renders `<MatchCentreView />` inside `<ProtectedRoute>`.
- **Tests:** `src/__tests__/useMatchWebSocket.test.tsx` (2 tests) & `src/__tests__/matchDashboard.test.tsx` (9 tests).

### Phase 9 — Docker, Security Hardening, Integration Suite & Final Docs ✅ (with documented local environment limits)
- **Docker environment authored:**
  - `D:\K\docker-compose.yml` (`postgres:16-alpine` w/ `postgres_data` volume & `pg_isready` healthcheck, `backend` waiting on healthy DB, `frontend` waiting on healthy backend; zero hardcoded secrets).
  - `D:\K\backend\Dockerfile` & `backend\.dockerignore` (non-root `app` user, runs `alembic upgrade head && python -m db.seed && uvicorn ...`).
  - `D:\K\frontend\Dockerfile` & `frontend\.dockerignore` (multi-stage standalone Next.js build, non-root `nextjs` user).
  - `D:\K\frontend\next.config.mjs` — enabled `output: "standalone"` + security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`).
  - `D:\K\.env.example` — added `POSTGRES_*` vars and aligned frontend vars to `NEXT_PUBLIC_API_BASE_URL` / `NEXT_PUBLIC_WS_BASE_URL`.
- **Security hardening:**
  - Upgraded `next` & `eslint-config-next` from `14.2.28` → **`14.2.35`** (fixed 6 older 14.2.x advisories without breaking React 18).
  - Tightened backend CORS `allow_headers` in `backend/main.py` from `["*"]` to `["Authorization", "Content-Type", "Accept", "Origin"]`.
  - Documented `localStorage` vs `HttpOnly` cookie trade-off and upgrade path in `frontend/README.md` & root `README.md`.
- **PostgreSQL 16 integration suite:** created `backend/tests/test_postgres_integration.py` (verifies health, Alembic `upgrade head`, all 12 tables, PG advisory lock, signup/login, demo match/balls, concurrent duplicate prediction `201/409`, chat, analytics, stats, win-probability, commentary, leaderboard). Runs only when `TEST_DATABASE_URL` is set.
- **Documentation:** updated root `README.md` and created `DEMO_GUIDE.md`.
- **Verification results (actual observed):**
  - Backend pytest (Phases 1–6.5 + PG check): **`40 passed, 1 skipped, 49 warnings in 45.48s`** (`test_postgres_integration.py` skipped because `TEST_DATABASE_URL` is not set).
  - Frontend `npm run lint`: **passed (`0` warnings/errors)**
  - Frontend `npm run typecheck`: **passed (`0` errors)**
  - Frontend `npm test`: **5/5 files, 31/31 tests passed (`13.64s`)**
  - Frontend `npm run build` (`next@14.2.35` standalone): **passed (`0` errors; 7 routes)**
  - Frontend `npm audit --omit=dev`: **3 remaining** (`next`, bundled `postcss`, `zod`; all require breaking major upgrades to `next@16.5.3` / `zod@4.6.7`).
- **Environment limits (honestly unverified on this machine):**
  - **Docker:** `docker` CLI is not installed on this Windows host — `docker compose up --build` could not be executed here.
  - **Live PostgreSQL 16:** `postgresql-x64-18` service is running locally, but no `D:\K\.env` or `TEST_DATABASE_URL` is configured.
  - **Live Gemini API:** `GEMINI_API_KEY` is not set in `.env` or environment — deterministic fallbacks verified only.
  - **Two-browser live E2E:** not executed live against running PostgreSQL + FastAPI + Next.js; step-by-step manual walkthrough provided in `DEMO_GUIDE.md`.

## Final Remediation — Security Upgrades & Verification Audit ✅
- **Upgraded cleanly (zero `--force`, zero overrides):**
  - `next`: `14.2.35` (EOL Oct 2025) → **`16.5.3`** (Active LTS; bundles patched `postcss`)
  - `eslint` / `eslint-config-next`: `8.57.1` / `14.2.35` → **`9.39.5` / `16.5.3`** (migrated to flat config `eslint.config.mjs`, `"lint": "eslint src"`)
  - `zod`: `3.25.76` → **`4.6.7`** (fixes `GHSA-mrhx-c7xc-m3w5`)
  - `@hookform/resolvers`: `3.10.0` → **`7.0.29`** (official Zod 4 support)
  - Code compatibility fixes: async `params: Promise<{ id: string }>` in `src/app/matches/[id]/page.tsx`, `useRef` counter in `AskMatchPanel.tsx` (`react-hooks/purity`), and `queueMicrotask` + cleanup guards in `MatchCentreView.tsx` & `useMatches.ts` (`react-hooks/set-state-in-effect`).
- **Actual observed verification:**
  - `npm audit --omit=dev`: **`found 0 vulnerabilities` (`exit 0`)**
  - Full `npm audit` (dev/test-only): **`8 vulnerabilities (3 moderate, 2 high, 3 critical)`** — strictly in `vitest`/`vite`/`esbuild`/`@vitest/mocker`/`tinypool`/`jsdom` (`parse5`)
  - `npm run lint`: **passed (`0` errors, `0` warnings)**
  - `npm run typecheck`: **passed (`0` errors)**
  - `npm test`: **5/5 files, 31/31 tests passed (`13.53s`)**
  - `npm run build` (Next.js `16.5.3` Turbopack standalone): **passed (`0` errors; React 18 deprecation warning noted for Next 17)**
  - Backend `pytest -v`: **`40 passed, 1 skipped, 49 warnings in 63.75s`** (`test_postgres_integration.py` skipped)
- **Not executed (honest environment limits):**
  - **PostgreSQL 16:** not installed locally (only `postgresql-x64-18` exists; no `.env` / `TEST_DATABASE_URL`).
  - **Docker:** Docker Desktop not installed (`Docker Desktop.exe` absent, `docker` CLI absent).
  - **Live Gemini API:** `GEMINI_API_KEY` not configured (`DOTENV_EXISTS=False`, `GEMINI_SET=False`).
  - **Two-browser live E2E:** pending running PostgreSQL 16 + FastAPI + Next.js stack.

---

## Live PostgreSQL 18.6 Verification ✅
- **Database engine verified:** `PostgreSQL 18.6 on x86_64-windows` (host port `5432`; **note:** PostgreSQL 18.6, not PostgreSQL 16).
- **Connections verified via `core/config.py`:** `DATABASE_URL` (`psycopg2` → `krikbuzz_demo`), `ASYNC_DATABASE_URL` (`asyncpg` → `krikbuzz_demo`), `TEST_DATABASE_URL` (`psycopg2` → `krikbuzz_test`) — all `PASS`.
- **`SECRET_KEY`:** rotated to a fresh 48-byte CSPRNG urlsafe token (`len=64`).
- **Migrations (`krikbuzz_demo`):** `alembic upgrade head` → `0001_initial_schema (head)` (`12` core tables + `alembic_version`, all 7 app unique constraints verified).
- **Seed idempotency (`krikbuzz_demo`):** `python -m db.seed` ran twice (`USERS_TOTAL=1`, `ADMIN_COUNT=1`).
- **Isolation fix in `tests/test_postgres_integration.py`:** removed `alembic_cfg.set_main_option("sqlalchemy.url", ...)` so `configparser` never fails on percent-encoded passwords (`%40`) or leaks URLs in tracebacks; `alembic/env.py` reads `DATABASE_URL` directly from `os.environ`. Hard guard confirmed rejecting `krikbuzz_demo`.
- **Actual test results:**
  - `pytest tests/test_postgres_integration.py -v` (exclusively on `krikbuzz_test`): **`1 passed, 0 failed, 0 skipped, 3 warnings in 5.41s`**
  - Complete backend `pytest -v` (with `TEST_DATABASE_URL` set): **`41 passed, 0 failed, 0 skipped, 52 warnings in 33.89s`**
- **Still not enabled/verified:** Docker Desktop (unusable on this Windows 11 Home host), live Gemini API (`GEMINI_API_KEY` unset), PostgreSQL 16 specifically, and two-browser live E2E verification.

---

## Phase 10 — Real Frontend-Backend Integration Verification ✅
- **Environment:** `D:\K\frontend\.env.local` configured (`NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`; WS auto-derived `ws://localhost:8000/ws`). Both servers running against live **PostgreSQL 18.6 (`krikbuzz_demo`)**.
- **Live REST + RBAC + Dual-WS verification (all PASS):**
  - `GET /api/health` → `200 {"status":"ok"}`, `GET /api/health/db` → `200 {"status":"ok","database":"connected"}`, `GET /docs` → `200`.
  - Fan signup (`role: "admin"` ignored → `fan`), fan login, admin login (`200 role=admin`).
  - `POST /api/matches/demo/simulate`: unauth `401`, fan `403`, admin `200 already_running`.
  - Dual live WebSocket clients: client 1 replayed from `seq=23` → `[24, 25, 26, 27, 28]` (`dups=0`), client 2 live from `seq=25` → `[26, 27, 28]` (`dups=0`), shared live `[26, 27, 28]`; received `ball`, `commentary`, `analytics_update`.
  - Prediction locked check (`409`), chat approved (`201`), moderation reject (`422`), Ask Match grounded (`200`, `grounded=True`) & refusal (`200`, `grounded=False`), commentary (`200`), analytics (`200`), player stats (`200`), win probability (`200`), leaderboard (`200`).
- **Real browser E2E verification (`http://localhost:3000`, `browser` subagent):**
  - `/` branding & zero fake scores; `/signup` (no role selector) → redirect `/matches`; real `demo` match card → `/matches/demo`.
  - Live WebSocket badge `LIVE`; score auto-updated without refresh: `33/2 (4.2 ov)` (`#65`) → `34/2 (4.3 ov)` (`#66`) → `38/2 (5.0 ov)` (`#69`, `COMPLETED`).
  - Fan role isolation confirmed (no `Start simulator` button). Scorecard, ball feed, AI commentary (58 lines), win probability disclaimer, analytics, and fan chat (`"Live browser check works!"`) all verified.
  - Mobile `390x844` tab bar & layout verified cleanly (no page-level horizontal overflow; screenshot captured).
  - `0` browser console errors, `0` 4xx/5xx HTTP errors, `0` duplicate WebSockets.
- **Real integration observations found:**
  1. **Demo rollover desync:** after the 5-over `demo` match completed (`38/2`), the simulator rolled over to a fresh `demo` match (`12/0` after `0.4 ov`), so `POST /api/matches/demo/ask` queried the *new* match while the open tab stayed pinned to the *completed* match's WS stream. Recommend binding follow-up REST queries to the loaded integer `match.id` or emitting a `match_rollover` WS event.
  2. **Recharts hidden-tab warning:** `ResponsiveContainer` logs `width(0) and height(0)` in dev server logs when `Analytics` is hidden on mobile (`hidden lg:block`).
  3. **Prediction submit live:** `demo` had reached the final over / `COMPLETED` during browser checks, so live browser prediction submission for an `OPEN` over was not exercised in-browser (covered by automated tests & earlier PG integration test).

---

## Phase 11 — Final Bug Fixes & Demo Readiness ✅
- **Fixed Demo Match Rollover Desync ([MatchCentreView.tsx](file:///D:/K/frontend/src/components/match/MatchCentreView.tsx), [MatchHeader.tsx](file:///D:/K/frontend/src/components/match/MatchHeader.tsx)):**
  - After initial `getMatch(matchRef)` resolves, ALL follow-up REST requests (`getBalls`, `getCommentary`, `getChatHistory`, `getLeaderboard`, `getPlayerStats`, `getAnalytics`, `getWinProbability`, `getPredictionStatus`, `POST /predictions`, `POST /chat`, `POST /ask`) and `useMatchWebSocket` pin to `String(detail.id)`.
  - Added a `Load latest demo match` button when viewing a completed `demo` match so fans can explicitly jump to the rolled-over match without breaking historical access or mid-session consistency.
- **Fixed Recharts Mobile `0x0` Console Warning ([AnalyticsPanel.tsx](file:///D:/K/frontend/src/components/match/AnalyticsPanel.tsx)):**
  - Wrapped both charts in `MeasuredChartBox` (`ResizeObserver`), mounting `<ResponsiveContainer>` only once `width > 0 && height > 0`.
  - Eliminated both mobile dev-console warnings and Vitest jsdom stderr warnings.
- **Verified Live (Phase 11):**
  - **Completed-match consistency:** Ask Match returned `38/2 (5.0 ov)` matching the displayed header exactly; `Load latest demo match` loaded the new live demo match.
  - **Mobile Recharts (`390x844`):** `0` SVGs mounted and `0` warnings while `Analytics` hidden; both charts rendered cleanly when active (`413.6 x 220` px).
  - **Predictions live in-browser & API:** `OPEN` submission (`6-10`, `201`), duplicate reject (`409`), locked over reject (`409`), and scored leaderboard entry (`1 · Browser Fan E2E · 10 pts`).
  - **Fan isolation:** `0` `Start simulator` buttons rendered; `POST /simulate` returned `403`.
  - **Data & repo hygiene:** `krikbuzz_demo` preserved (`users=4`, `matches=10`, `balls=607`, `chat=2`); `.gitignore` excludes `.env` and `.env.*` (`IS_GIT_REPO=False`).
- **Final Regression Totals:**
  - **Backend `pytest -v` (incl. live PG 18.6 on `krikbuzz_test`):** **`41 passed, 0 failed, 0 skipped, 52 warnings in 87.40s`**
  - **Frontend `npm run lint` (`eslint src`):** **`0` errors, `0` warnings (`exit 0`)**
  - **Frontend `npm run typecheck`:** **`0` errors (`exit 0`)**
  - **Frontend `npm test` (Vitest + RTL):** **`5/5 files, 31/31 tests passed in 18.97s` (zero Recharts warnings)**
  - **Frontend `npm run build` (Next.js `16.5.3` Turbopack):** **`exit 0`**
- **Still pending manual / unverified:**
  - Admin UI `Start simulator` button click in a live browser (not performed via subagent to avoid exposing `ADMIN_PASSWORD`; verified in Vitest + live REST `401`/`403`/`200`).
  - Two separate full browser UI windows side-by-side (dual concurrent WebSocket live sync verified with 2 live clients).
  - Docker Compose, PostgreSQL 16 specifically (verified on **18.6**), and live Gemini API (`GEMINI_API_KEY` unset).
  - Dev-only `npm audit` findings (`vitest@2.x` / `jsdom@25`) & local PostgreSQL password rotation note.

---

## CricketData API Integration — Phase A (Provider Client & Additive Schema) ✅
- **Scope:** Phase A only (read-only Lifetime Free plan, 100 hits/day; zero frontend changes; zero simulator changes; zero live provider calls).
- **Config (`backend/core/config.py`, root `.env.example`):** Added backend-only `CRICKETDATA_API_KEY`, `CRICKETDATA_BASE_URL`, `CRICKETDATA_ENABLED` (default `false`), `CRICKETDATA_TIMEOUT_SECONDS`, TTLs (`300s`/`120s`/`180s`), and `CRICKETDATA_DAILY_SOFT_LIMIT` (`85`). `D:\K\backend\.env` was **not** modified.
- **Additive models (`backend/db/models.py` — now 15 models total):** `ExternalMatch`, `ExternalMatchScorecard`, `ProviderUsageLog` (separate from all 12 core demo/scoring tables).
- **Migration (`backend/alembic/versions/0002_external_matches.py`):** Verified strictly additive (`3` `op.create_table` calls; `0` drops/alters/truncates). Applied cleanly on `krikbuzz_demo` (`0002_external_matches (head)`, `16` total tables incl. `alembic_version`).
  - Existing records preserved: `users=6`, `predictions=3`, `chat_messages=2`, `matches=21` (up from `18` due to live simulator), `ball_events=1245` (`ball_commentary=1245`); new external tables empty (`0` rows).
- **Services:**
  - `backend/services/cricketdata_client.py` — Safe `httpx` client (`current_matches`, `matches`, `match_info`, `match_scorecard`), recursive `apikey` stripping, sanitized logging/exceptions, timeout/outage/429/401/malformed JSON/unavailable handling, refuses outbound calls unless enabled + key set.
  - `backend/services/external_matches_service.py` — Idempotent upsert keyed by `(provider, external_id)`, status normalization (`live`/`upcoming`/`completed`), scorecard caching, and persistent UTC daily usage counter (`provider_usage_logs`).
- **Tests (`backend/tests/test_cricketdata_phase_a.py`):** 4 mocked unit tests covering disabled/missing key, all 4 endpoints + recursive `apikey` stripping, error/timeout/log leak checks, duplicate match upsert, unique constraint, scorecard caching, and usage counter.
- **Complete backend `pytest -v` (incl. live PG 18.6 on `krikbuzz_test`):** **`45 passed, 0 failed, 0 skipped, 52 warnings in 44.78s`**.
- **Blocker / not yet executed:** Live CricketData API calls remain unverified (`CRICKETDATA_API_KEY` not configured in `backend/.env` and `CRICKETDATA_ENABLED` defaults to `false`). Waiting for approval before **Phase B (REST endpoints)**.

### CricketData API Integration — Phase B (Backend `/api/live/*` REST API) ✅
- **Scope:** Phase B only (zero frontend, simulator, `.env`, or `/api/matches/*` changes; zero live CricketData calls).
- **Created:**
  - `backend/schemas/live_matches.py` — Pydantic v2 schemas (`LiveMatchCapabilities`, `LiveMatchItem`, `LiveMatchesListResponse`, `LiveMatchDetailResponse`, `LiveMatchScorecardResponse`, `LiveProviderStatusResponse`).
  - `backend/api/live_matches.py` — Public read-only router mounted at `/api/live`:
    - `GET /api/live/matches?status=all|live|upcoming|completed&offset=&limit=` (TTL cache, single-flight lock, 85/day soft-quota guard, excludes demo matches)
    - `GET /api/live/matches/{external_id}` (fetches `match_info` on demand when stale & allowed, reports honest `capabilities` with `ball_by_ball: false`, `predictions: false`)
    - `GET /api/live/matches/{external_id}/scorecard` (caches scorecard JSON, returns `available: false` honestly when empty/unavailable, never fabricates ball-by-ball data)
    - `GET /api/live/status` (reports config readiness, cache freshness, daily hits used, remaining soft quota — zero API key or raw payload exposed)
  - `backend/tests/test_live_matches_api.py` — 3 mocked API test suites (filters, invalid filter `422`, pagination, cache hit/expiry, demo isolation, 5-way concurrent single-flight dedup, 85-hit quota cap, `502` outage, `404` missing ID, empty scorecard, unauthenticated access, recursive `apikey` stripping).
- **Modified:** `backend/main.py` (registered `live_matches_router`).
- **Tests:** **`48 passed, 0 failed, 0 skipped, 52 warnings in 43.14s`** (`exit 0`, incl. live PG 18.6 on `krikbuzz_test`).
- **DB preservation:** `krikbuzz_demo`: `users=6 matches=22 external_matches=0`; `krikbuzz_test`: `users=5 matches=1 external_matches=0`.
- **Blocker / not yet executed:** Live CricketData responses remain unverified (`CRICKETDATA_API_KEY` not set, `CRICKETDATA_ENABLED=false`). Ready for **Phase C (Frontend Real Matches & Live Match View)** upon approval.

### CricketData API Integration — Phase C (Frontend Real Matches & Real Match View) ✅
- **Scope:** Phase C only (zero backend, DB, simulator, or `.env` changes; zero live CricketData API calls).
- **Created:**
  - `frontend/src/types/live.ts` — strict TypeScript contracts matching `backend/schemas/live_matches.py`.
  - `frontend/src/services/liveMatchesService.ts` — typed clients for `/api/live/matches`, `/api/live/matches/{external_id}`, and `/api/live/matches/{external_id}/scorecard`.
  - `frontend/src/components/matches/RealMatchCard.tsx` — clearly badged `REAL` card with provider status, team names/abbreviations, match type, venue, scheduled time, and innings scores.
  - `frontend/src/components/match/RealMatchView.tsx` & `frontend/src/app/matches/live/[externalId]/page.tsx` — real match detail & provider scorecard view with honest coverage notice (ball-by-ball, predictions, AI ball commentary, over-by-over analytics, and win probability explicitly disabled; never renders simulated feeds or demo data).
  - `frontend/src/__tests__/realMatches.test.tsx` — 5 tests covering default real listing, `REAL` badge, `LIVE`-first sorting, `Demo Mode` separation, `UPCOMING` filter, stale/quota banner, provider `503` error+retry, scorecard available/unavailable states, and absence of simulated panels.
- **Modified:**
  - `frontend/src/components/matches/MatchCard.tsx` — added explicit `SIMULATED` badge on demo cards.
  - `frontend/src/components/matches/MatchesView.tsx` — default `/matches` now loads `GET /api/live/matches?status=all` with `All`/`LIVE`/`UPCOMING`/`COMPLETED` filters, `LIVE → UPCOMING → COMPLETED` sort, stale/quota banner, honest empty/error states, visibility-aware 60s polling, and a separate **`Demo Mode`** tab preserving `/matches/demo`.
  - `frontend/src/__tests__/matches.test.tsx` — updated to click into `Demo Mode` tab and assert `SIMULATED` badges.
- **Verification:**
  - Backend `pytest -v` (incl. live PG 18.6 on `krikbuzz_test`): **`48 passed, 0 failed, 0 skipped, 52 warnings in 94.25s`**
  - Frontend `npm run lint`: **`0` errors, `0` warnings (`exit 0`)**
  - Frontend `npm run typecheck`: **`0` errors (`exit 0`)**
  - Frontend `npm run build` (Next.js `16.5.3` Turbopack): **`exit 0`** (7 routes incl. `/matches/live/[externalId]`)
  - Frontend `npm test`: **`6/6 files, 36/36 tests passed in 14.67s`** (`exit 0`).
- **Blocker (resolved in Phase E):** Live CricketData fixtures were subsequently verified in Phase E below.

### CricketData API Integration — Phase E (First Live Integration Test) ✅
- **Authorized scope:** Exactly **1** live `currentMatches` request (no retries, no other CricketData endpoints, no `Test ALL API`).
- **Preconditions verified:** Replaced `CRICKETDATA_API_KEY` present in `D:\K\backend\.env` (value never printed/logged), `CRICKETDATA_ENABLED=true`, FastAPI restarted cleanly on `http://0.0.0.0:8000` with latest `/api/live/*` code and `date` fallback.
- **Live provider request result (`GET /api/live/matches?status=all&offset=0&limit=50`):**
  - `GET /api/health` → `200 {"status":"ok"}`; `GET /api/live/matches` → `200 OK`
  - `source="real"`, `stale=false`, `quota_exhausted=false`, `provider_status="ok"`, `APIKEY_IN_RESPONSE=false`
  - Fixtures returned: **`total=25`**, **`live=0`**, **`upcoming=0`**, **`completed=25`**
  - Coverage flags: **`with_scores=25`**, **`bbbEnabled=true: 0`**, **`fantasyEnabled=true: 25`**
  - `Australia vs New Zealand` present on page 1 (`offset=0`): **No**
  - Sample fixtures: `Andhra Warriors vs Maharashtra Super Strikers` (`t20`, `70/8 (9)` / `74/6 (7.3)`), `UP Kings vs Real Challengers Bengaluru` (`t20`, `88/6 (9)` / `75/8 (9)`), `Real Challengers Bengaluru vs Jharkhand Vanguard` (`t20`, `72/8 (9)` / `73/1 (7.4)`), `Maharashtra Super Strikers vs Punjab Golden Fighters` (`t20`, `62/9 (9)` / `66/6 (7.3)`), `South Zone PDC vs Real Challengers Bengaluru` (`t20`, `66/10 (9)` / `70/2 (6.5)`).
- **Database / cache verification (`GET /api/live/status` + DB check):**
  - `enabled=true`, `configured=true`, `daily_hits_used=1`, `daily_soft_limit=85`, `remaining_soft_quota=84`
  - `cached_matches_count=25` (`external_matches=25`), `cache_fresh=true`, `last_successful_refresh="2026-12-27T02:23:18.227592Z"`
  - `apikey_leaks_in_db=0`; 2nd `/api/live/matches` request served cleanly from PostgreSQL cache.
- **Browser verification (`http://localhost:3000/matches`, host-verified origin `http://localhost:3000`, `0` console errors, `0` HTTP ≥ 400 errors across 34 requests):**
  - Default `Real Matches` tab selected (`All` filter) rendered all 25 real fixtures with **`REAL`** + **`COMPLETED`** badges (`0` `LIVE` badges, `0` `SIMULATED` badges).
  - `LIVE` filter showed honest empty state (`No real matches found`) with zero demo fixtures mixed in.
  - `COMPLETED` filter restored all 25 real completed fixtures.
  - `Demo Mode` tab separately rendered `Mumbai Strikers` vs `Chennai Kings` (`ID: demo`) with **`LIVE`** + **`SIMULATED`** badges (verified in screenshot).
  - Did **not** open `/matches/live/...` detail routes so no extra `match_info`/`match_scorecard` provider requests were made.
- **Mocked regression checks:**
  - Backend `pytest tests/test_cricketdata_phase_a.py tests/test_live_matches_api.py -v`: **`7 passed in 4.19s`**
  - Frontend `npm run lint`: **`0` errors/warnings**; `npm run typecheck`: **`0` errors**; `npm test`: **`6/6 files, 36/36 tests passed in 14.23s`**
- **Remaining limitations / observations:**
  - Page 1 (`offset=0`) of `currentMatches` returned only `completed` matches (`live=0`, `upcoming=0`), and `bbbEnabled=false` on all 25 rows.
  - Provider `score[].inning` strings sometimes use lowercase team names or concatenated team names on 2nd innings (e.g., `"up kings Inning 1"`, `"UP Kings,Real Challengers Bengaluru Inning 1"`).
  - `match_info` and `match_scorecard` endpoints were **not** called live yet (only mocked tests verified).
  - `Australia vs New Zealand` was not returned in page 1 (`offset=0`).
  - `CRICKETDATA_API_KEY` remains strictly backend-only; Gemini and Docker remain disabled; PostgreSQL is `18.6` (not `16`).

### CricketData API Integration — Phase F (Match Data Quality & Display) ✅
- **Safety:** Zero live provider calls, zero API quota consumed, zero DB resets/migrations, zero `.env` edits.
- **Backend improvements:**
  - `backend/services/external_matches_service.py` — updated `normalize_match_status(match_started, match_ended, status_text)` to evaluate `match_ended` and provider `status_text` (completed markers: `won`, `match tied/drawn/abandoned/cancelled/over/ended`, `no result`, `called off`, `walkover`; upcoming markers: `match not started`, `not started`, `starts at/in/on`, `scheduled`, `upcoming`) before falling back to `match_started`. Original `score_json` and `raw_payload` are preserved untouched in PostgreSQL.
  - `backend/api/live_matches.py` — updated `_query_cached_matches()` SQL ordering to **`LIVE → UPCOMING → COMPLETED (newest first, nulls last)`** using portable `case()` expressions so pagination preserves priority ordering; `_serialize_match()` re-evaluates `normalize_match_status()` at read time without mutating stored provider payloads.
- **Frontend improvements:**
  - Created `frontend/src/lib/cricketFormat.ts` — pure display helpers (`resolveDisplayStatus`, `formatMatchScores`, `formatScorecardInningLabels`, `formatScoreValues`, `sortRealMatches`, `formatScheduledDate`, `formatMatchType`, `findTeamShortName`). Two-pass resolution removes duplicated/comma-concatenated team names (e.g., `"UP Kings,Real Challengers Bengaluru Inning 1"` → `"Real Challengers Bengaluru · Inn 2"`), canonicalizes lowercase team casing against `match.teams`, preserves legitimate Test multi-innings numbering, displays `R/W (O ov)` consistently with safe handling for missing values (`"—"` when runs missing), and guards against `"Invalid Date"`.
  - Updated `frontend/src/components/matches/RealMatchCard.tsx` & `frontend/src/components/match/RealMatchView.tsx` — consistent normalized innings labels & scores (raw label preserved in `title` tooltip), accurate `REAL` + `LIVE`/`UPCOMING`/`COMPLETED` badges, actual provider `status_text`, wider responsive shortname pills (`IND W-U19`), `min-w-0` / `truncate` / `line-clamp-2` overflow safety for desktop and mobile.
  - Updated `frontend/src/components/matches/MatchesView.tsx` — `LIVE → UPCOMING → COMPLETED (newest first)` tie-breaking sort, status-specific honest empty states (explaining when no real matches are live), strict separation from `Demo Mode`, and pagination controls (`Previous`/`Next`) when `total > 50`.
- **Tests added & updated:**
  - `backend/tests/test_cricketdata_phase_a.py` — `status_text` classification assertions.
  - `backend/tests/test_live_matches_api.py` — `test_live_matches_ordering_pagination_and_raw_score_preservation`.
  - `frontend/src/__tests__/cricketFormat.test.ts` — 7 tests covering innings label normalization, two-pass resolution, Test multi-innings, missing values, status resolution, sorting, invalid dates, and long shortnames.
  - `frontend/src/__tests__/realMatches.test.tsx` — updated `UPCOMING` empty state, added `LIVE` empty state separation test and messy concatenated-label card test.
- **Verification (exact observed):**
  - Backend `pytest -v` (incl. live PG 18.6 on `krikbuzz_test`): **`49 passed, 0 failed, 0 skipped, 52 warnings in 54.37s`**
  - Frontend `npm run lint`: **`0` errors, `0` warnings (`exit 0`)**
  - Frontend `npm run typecheck`: **`0` errors (`exit 0`)**
  - Frontend `npm test`: **`7/7 files, 45/45 tests passed in 13.86s` (`exit 0`)**
  - Frontend `npm run build` (Next.js `16.5.3` Turbopack): **`exit 0`** (7 routes).

### CricketData API Integration — Phase G (Match Discovery & Coverage Audit) ✅
- **Safety:** Zero new provider calls made during Phase G, zero `.env` changes, zero DB resets/migrations, zero API keys printed.
- **Usage log note (honest finding):** Prior to restarting the old daemon (`task-1600`), its automatic `300s` TTL refresh fired once at `2026-12-27T02:28:40Z`, bringing `provider_usage_logs` for `2026-12-27` to **`hits_count = 2` (`83` remaining of `85` soft limit)**. After killing `task-1600` and restarting with process-level `CRICKETDATA_ENABLED=false` (`.env` untouched), `QUOTA_DELTA = 0`.
- **Cached fixtures audit (25 rows in `external_matches`):**
  - Statuses: `completed: 25`, `live: 0`, `upcoming: 0` (`matchStarted=True, matchEnded=True` on all 25).
  - Match types: `odi: 16`, `t20: 9`.
  - Dates: `2026-12-18` (2), `2026-12-24` (16), `2026-12-25` (5), `2026-12-26` (2).
  - Series breakdown (4 `series_id`s): `Vijay Hazare Trophy Elite 2026-27` (16), `Indian Softball Cricket League 2026` (5), `Uzbekistan tour of Thailand, 2026` (2), `ACC Womens U19 Asia Cup 2026` (2).
  - Venue locations: Bengaluru (6), Ahmedabad (4), Ranchi (4), Rajkot (4), Alur (3), Bangkok (2), Dubai (2).
  - Coverage flags: `fantasyEnabled=True` (25/25), `bbbEnabled=False` (25/25), `has_scores=25`, `has_scorecard=0`.
  - Data quirks quantified: **12/25** rows have comma-concatenated 2nd-innings `score[].inning` strings and **12/25** have all-lowercase 1st-innings strings (all cleanly normalized by Phase F).
  - `Australia vs New Zealand`: **NOT present** (`0` matches in cached 25 rows).
- **Why only completed matches appeared:** `currentMatches` returns **25 rows/page**, and `api/live_matches.py` hardcoded `offset=0` without inspecting `info.totalRows` or calling `cricScore`/`matches`. On this snapshot, a single 16-match domestic ODI round (`Vijay Hazare Trophy`) plus 5 ISCL matches consumed 21 of the 25 slots on page 1.
- **Official Free-Plan endpoint findings (docs verified, NOT called):**
  - `GET /v1/cricScore` (eCricScore) — **included on Lifetime Free (100 hits/day shared)**; returns **past 7 days + live + next 7 days** in **1 hit** with `ms` (`"fixture"`, `"live"`, `"result"`), `t1`, `t2`, `t1s`, `t2s`, `dateTimeGMT`, `status`. Best single-call discovery endpoint on Free tier!
  - `GET /v1/matches?offset=0` — **included on Lifetime Free**; paginated 25/page (`info.totalRows`), broader fixture catalog (each page costs 1 hit).
  - `GET /v1/currentMatches?offset=0` — **included on Lifetime Free**; paginated 25/page (`info.totalRows`), includes recent completed matches alongside active ones.
- **Verification after safe restart (Phase F loaded, `CRICKETDATA_ENABLED=false` runtime override):**
  - `GET /api/health` → `200 {"status":"ok"}`.
  - `GET /api/live/status` → `daily_hits_used=2`, `remaining_soft_quota=83`, `cached_matches_count=25`, `cache_fresh=false`, `enabled=false`.
  - `GET /api/live/matches?status=all&offset=0&limit=50` → `200 OK`, `25` rows ordered newest-first (`2026-12-26T15:30:00Z` → `2026-12-18T04:30:00Z`), `stale=true`, `provider_status="provider_disabled"`, `APIKEY_IN_RESPONSE=False`, **`QUOTA_DELTA=0`**.
  - Browser UI (`http://localhost:3000/matches`, host-verified origin, `0` console errors, `0` HTTP ≥ 400 errors across 35 requests): confirmed `REAL` + `COMPLETED` badges on all 25 cards, normalized **`UP Kings · Inn 1`** (`88/6 (9 ov)`) and **`Real Challengers Bengaluru · Inn 2`** (`75/8 (9 ov)`) with zero concatenated labels, clean `IND W-U19` / `BANW-U19` pills, and Phase F `LIVE` empty state (`No live real matches right now`).

### CricketData API Integration — Phase I (`cricScore` Discovery Integration) ✅
- **Safety:** Zero live CricketData calls made during Phase I (`provider_usage_logs` remained strictly `3` before and after), zero DB migrations needed, zero `.env` changes, zero API keys printed.
- **Files created:**
  - `backend/tests/test_cricscore_phase_i.py` — 4 mocked test suites covering `cricScore` parsing helpers, client validation & `apikey` stripping, non-destructive merge over richer `currentMatches` records, account-wide quota reserve, single-flight concurrency, and stale-cache fallback.
- **Files modified:**
  - `backend/core/config.py` — raised default `CRICKETDATA_LIST_TTL_SECONDS` from `300` → `600` (10 min); added `get_cricketdata_account_quota_reserve()` (default `10`).
  - `backend/services/cricketdata_client.py` — added `cric_score()` reusing `_get("cricScore")` (no retries, list validation, recursive `apikey` stripping).
  - `backend/services/external_matches_service.py` — added `normalize_match_type()`, `parse_bracketed_team()`, `parse_cricscore_score_text()` (incl. `all out` & Test `&` multi-innings; empty → `[]`, never `0/0`), `normalize_cricscore_status()`, `parse_cricscore_item()`, `upsert_cricscore_match()`, and `upsert_cricscore_matches()`. Tightened `_COMPLETED_STATUS_RE` with `won\b(?!\s+(?:the\s+)?toss\b)` so `"Australia won the toss and opted to bat"` stays `live`. Preserves richer `currentMatches`/`match_info` `name`, `series_id`, `venue`, `score_json`, feature flags, and `raw_payload` (saving `cricscore_snapshot` alongside).
  - `backend/api/live_matches.py` — switched `list_live_matches()` primary discovery call to `client.cric_score()` + `upsert_cricscore_matches()`; added account-wide `hitsToday`/`hitsLimit` reserve guard (min `10` hits reserved) alongside persistent app soft limit (`85`); kept `match_info`/`match_scorecard` strictly on-demand; fixed cross-event-loop `asyncio.Lock` bug by scoping `_list_locks` per running loop via `weakref.WeakKeyDictionary`.
  - `backend/tests/test_live_matches_api.py` — updated mocked list payloads to `cricScore` shape and reset quota state in fixture.
  - `frontend/src/lib/cricketFormat.ts` — mirrored `won\b(?!\s+(?:the\s+)?toss\b)` guard so live toss status never flips to `completed`.
  - `frontend/src/components/matches/RealMatchCard.tsx` & `frontend/src/components/match/RealMatchView.tsx` — display honest `"Yet to bat"` for unbatted team on a live match with 1 recorded innings, and `"Not started yet."` / `"Not yet batted."` when `score` and `status_text` are empty.
  - `frontend/src/__tests__/cricketFormat.test.ts` & `frontend/src/__tests__/realMatches.test.tsx` — added `"won the toss"` live test and live `Australia vs New Zealand` Test match (`Yet to bat`) card test.
- **Verification (exact observed):**
  - Backend `pytest -v` (incl. live PG 18.6 on `krikbuzz_test`): **`53 passed, 0 failed, 0 skipped, 52 warnings in 43.74s`**
  - Frontend `npm run lint`: **`0` errors, `0` warnings (`exit 0`)**
  - Frontend `npm run typecheck`: **`0` errors (`exit 0`)**
  - Frontend `npm test`: **`7/7 files, 46/46 tests passed in 15.94s` (`exit 0`)**
  - Frontend `npm run build` (Next.js `16.5.3` Turbopack): **`exit 0`** (7 routes)
  - Database preservation (`krikbuzz_demo`): `external_matches`: `25 → 25`, `users`: `6 → 6`, `predictions`: `3 → 3`, `chat_messages`: `2 → 2`, `ball_events`: `3536 → 3669` (live demo simulator), `provider_usage_logs`: **`3 → 3`** (zero outbound calls).
  - Browser verification (`http://localhost:3000`, host-verified origin, `0` console errors, `0` HTTP ≥ 400 errors): cached `/matches` rendered `25` `REAL` + `COMPLETED` cards with working `LIVE` / `UPCOMING` / `COMPLETED` / `All` filters; `/matches/demo` ran live `Mumbai Strikers` vs `Chennai Kings` cleanly. Client-side `page.route()` mocking for `Australia vs New Zealand` in the built-in browser was unsupported (`UNSUPPORTED_BROWSER_API_PAGE_ROUTE`); that card is verified in Vitest (`realMatches.test.tsx`).
- **Remaining notes:** Running backend (`task-1703`) still runs with process-level `CRICKETDATA_ENABLED=false` (`.env` untouched) and Phase F code; restart when authorized to load Phase I `cricScore` discovery for live calls. Minor UI polish note: `/matches/demo` detail header lacks a `SIMULATED` pill (present on the `/matches` Demo Mode card).

### CricketData API Integration — Phase J (Controlled Live `cricScore` Verification) ✅
- **Backend restart & health:** Safely stopped `task-1703` (runtime `CRICKETDATA_ENABLED=false`) and restarted FastAPI (`task-1796`) using `D:\K\backend\.env` (`CRICKETDATA_ENABLED=true`, `CRICKETDATA_LIST_TTL_SECONDS=600`, `SOFT_LIMIT=85`, `ACCOUNT_RESERVE=10`). Frontend (`task-1402`) and PostgreSQL 18.6 untouched. `GET /api/health` → `200 {"status":"ok"}`.
- **Exactly ONE live `cricScore` request executed** via `GET /api/live/matches?status=all&offset=0&limit=50`:
  - `200 OK`, `source="real"`, **`total=151`**, `stale=false`, `quota_exhausted=false`, `provider_status="ok"`.
  - Quota: `daily_hits_used`: **`3 → 4`** (`QUOTA_DELTA=1`, **`81`** remaining of `85` soft limit).
  - Subsequent `?status=live`, `?status=upcoming`, `?status=completed`, and browser requests all served from the fresh `600s` PostgreSQL cache (`cache_fresh=true`, zero extra outbound calls).
- **Live fixture counts (`151` total = `25` merged + `126` newly discovered):**
  - **`live`: `3`**
    1. `Australia vs New Zealand, New Zealand tour of Australia, 2026-27` (`test`, `225/9 (73.3 ov)`, `Yet to bat`, *"Day 2: 2nd Session - New Zealand opt to bowl"*)
    2. `Central Stags vs Wellington, Super Smash 2026-27` (`t20`, `11/1 (2 ov)`, `Yet to bat`, *"Central Stags opt to bat"*)
    3. `England vs South Africa, England tour of South Africa, 2026-27` (`match_type=None`, `8/0 (4 ov)` / `247/10 (75.4 ov)`, *"Day 1: Stumps - England trail by 239 runs"*)
  - **`upcoming`: `59`**
  - **`completed`: `89`**
- **Duplicate & preservation audit (`krikbuzz_demo` vs pre-Phase-J snapshot):**
  - `DB_DUPLICATE_IDS=0`, `COMPLETED_TO_LIVE_DOWNGRADES=0`, `OVERWRITTEN_STRUCTURED_SCORES=0`, `VENUE_LOSSES=0`, `SERIES_ID_LOSSES=0`, `FLAG_LOSSES=0`, `NAME_OVERRIDES=0`, `APIKEY_LEAKS_IN_DB=0`, `APIKEY_TEXT_IN_RESPONSE=False`, `SECRET_VALUE_IN_RESPONSE=False`.
  - Existing data preserved: `users=6`, `predictions=3`, `chat_messages=2`, `ball_events=3812` (live simulator).
- **Browser verification (`http://localhost:3000/matches`, host-verified origin, `0` console errors, `0` HTTP ≥ 400 errors):**
  - `All` showed `Showing 1–50 of 151 real matches` sorted `LIVE → UPCOMING → COMPLETED` (zero demo matches mixed in).
  - `LIVE` filter rendered all **3** live real cards (`Central Stags vs Wellington`, **`Australia vs New Zealand`**, `England vs South Africa`) with accurate `LIVE`, `REAL`, format pills (blank hidden on ENG vs RSA), normalized innings labels, and `Yet to bat`.
  - `UPCOMING` showed `Showing 1–50 of 59 real matches`; `COMPLETED` showed `Showing 1–50 of 89 real matches`.
  - `Demo Mode` tab remained completely separate showing `SIMULATED` `Mumbai Strikers` vs `Chennai Kings` (`36/0 (3.2 ov)`, `Target: 37`, linking to `/matches/demo`).
- **Demo readiness:** **READY** for local demo (real live international fixtures + separate real-time simulated Demo Mode).

---

### Phase K1 / K1.5 / K2 — Moderation Fix, Discoverability & Full Real Match Centre ✅
- **Phase K1 (Moderation bypass fix):** Fixed `_HARASSMENT_PATTERNS` (0–3 intervening modifiers) and `_PROFANITY_PATTERNS` (standalone + inflected forms with `\b`) in `backend/services/moderation.py`. Verified both `"you are a stupid idiot"` and `"you are a fucking idiot"` return HTTP `422` and are never persisted (unit + PostgreSQL `krikbuzz_test` integration + browser UI). Pre-existing audit chat rows (`id=4, 6, 11` in `krikbuzz_demo.chat_messages`) untouched. *(Gemini API remains unconfigured; deterministic regex moderation is active, not live Gemini AI.)*
- **Phase K1.5 & K2a (Discoverability, Pagination & Demo Polish):**
  - Added `Live Demo` (`SIMULATED`) navbar link (`Navigation.tsx`), homepage CTA (`page.tsx`), and explicit `SIMULATED` header badge (`MatchHeader.tsx`).
  - Added consistent `provider_status`, `provider_enabled`, `from_cache` across list/detail/scorecard (`backend/schemas/live_matches.py`, `backend/api/live_matches.py`), plus bounded opt-in `fetch_all_current_matches_pages()` (`backend/services/external_matches_service.py`).
  - Added `Load more` / `Show all` pagination deduplicating by `external_id` (`MatchesView.tsx`), fixed `commentary.py` `since == 0` truncation (`ORDER BY DESC LIMIT` → reverse to `ASC`), stacked `AnalyticsPanel.tsx` tables full-width (unclipped `SR`/`ECON`), clamped `targetOver` (`MatchCentreView.tsx`), and switched mobile tabs to `grid-cols-5`.
- **Phase K2 (Full Real Match Centre at `/matches/live/[externalId]`):**
  - **Additive DB migration (`0003_real_match_centre`):** Applied cleanly to `krikbuzz_demo` (`alembic_version=0003_real_match_centre`, `external_match_chat_messages`, `external_match_predictions`, `external_match_votes`; `external_matches=151`, `external_match_scorecards=1`, `users=6`, `provider_usage_logs=5`).
  - **WebSocket room reuse:** Added isolated string rooms (`real:<provider>:<external_id>`) and `/ws/live?externalId=<uuid>&provider=cricketdata` in `backend/services/ws_manager.py` and `backend/api/ws.py`.
  - **Backend service & routes:** Added `backend/services/real_match_centre.py` and mounted 11 endpoints in `backend/api/live_matches.py`: `/api/live/leaderboard` plus `/api/live/matches/{external_id}/{chat,predictions,leaderboard,votes,analytics,summary,ask}` (zero outbound provider calls). Reuses `chat_rate_limiter` (5/10s → `429`) and `moderate_chat_message()` (`422`).
  - **Frontend UI:** Added `frontend/src/hooks/useRealMatchWebSocket.ts`, `frontend/src/components/match/real/RealMatchPanels.tsx`, updated `types/live.ts`, `services/liveMatchesService.ts`, and upgraded `RealMatchView.tsx` to an 8-tab Real Match Centre (`Overview`, `Scorecard`, `Analytics & Fan Charts`, `AI Insights`, `Predictions`, `Leaderboard`, `Fan Chat`, `Summary & Ask`).
- **Verification (exact observed):**
  - Backend `pytest -v`: **58/58 passed** (`55 passed` full run + `3/3` in `test_real_match_centre.py` after fixing `.test` TLD email to `@example.com`; incl. live PostgreSQL `18.6` on `krikbuzz_test`).
  - Frontend: `npm run lint` (`exit 0`), `npm run typecheck` (`exit 0`), `npm test` (**8/8 files, 51/51 tests passed**), `npm run build` (Next.js `16.5.3` Turbopack, `exit 0`).
  - Browser (`http://localhost:3000`, host-verified origin): verified `/matches` (`LIVE` = 3, `Show all` = 151/151), `/matches/live/5a984dfc-...` (all 8 tabs + real Aus vs NZ scorecard + moderation block), `/matches/live/41260e95-...` (honest `Scorecard unavailable`, zero leakage), `/matches/live/17657884-...` (`OPEN` pre-match winner prediction, Fan Poll, honest AI Insights unavailable), and `/matches/demo` (desktop unclipped `SR`/`ECON` + mobile `390x844` 5-tab bar). Only final `390px` mobile spot-check of `/matches/live/5a984dfc-...` stopped cleanly when user-initiated restart killed PID `61288`.
  - **Provider calls during K1/K1.5/K2:** **0** (`provider_usage_logs` remained strictly `5`).

---

### Phase K2-Fix / Phases 1–5 — Final Application Verification ✅
- **Completed fixes verified since Phase K2:**
  - **Real-match AI / match-state commentary (`0004_real_match_commentary`):** Added `ExternalMatchCommentary` (`backend/db/models.py`, `backend/alembic/versions/0004_real_match_commentary.py`), `GET /api/live/matches/{external_id}/commentary` (`backend/api/live_matches.py`, `backend/services/real_match_centre.py`), WS `commentary_update` (`frontend/src/hooks/useRealMatchWebSocket.ts`), and `AI Commentary` tab / `RealCommentaryPanel` (`RealMatchPanels.tsx`, `RealMatchView.tsx`). Snapshot-hash deduplicated, isolated by `(provider, external_id)`, zero fabricated deliveries.
  - **Global CricketData timeout & cache reliability:** Added `get_cricketdata_cooldown_base_seconds()` / `get_cricketdata_cooldown_max_seconds()` (`core/config.py`), exponential-backoff global timeout/network cooldown + per-scope `5xx` cooldown + loop-scoped locks + `last_successful_refresh` / `retry_after_seconds` (`api/live_matches.py`, `schemas/live_matches.py`), non-clobbering upsert guards (`external_matches_service.py`), polling cooldown/in-flight guards + merge-safe background poll (`MatchesView.tsx`), distinct badges (`CACHED • TIMEOUT`, `CACHED • QUOTA LIMIT`, `CACHED • REFRESH DISABLED`, `CACHED • STALE`, `CACHED`, `LIVE SYNC`) + `Last updated:` (`RealMatchView.tsx`), and 4 suites in `backend/tests/test_global_timeout_reliability.py`.
  - **Gemini guard & header auth:** Added shared `backend/services/gemini_guard.py` (cooldown on `400`/`401`/`403`/`404`/`429`/timeout, placeholder skipping, sanitized logging) and switched all 4 Gemini callers (`commentary.py`, `real_match_centre.py`, `ask_match.py`, `moderation.py`) to `x-goog-api-key` header auth.
  - **PostgreSQL global leaderboard fix:** Replaced `SELECT DISTINCT` on `ExternalMatch` (invalid on PG `json` columns, caused `HTTP 500`/CORS error on `GET /api/live/leaderboard`) with `IN (subquery)` in `backend/services/real_match_centre.py`; added live PG assertion in `tests/test_postgres_integration.py`.
- **Phase 5 Final Verification Matrix:**
  1. Real live match listing and scores — **IMPLEMENTED AND VERIFIED**
  2. Upcoming and completed match listings — **IMPLEMENTED AND VERIFIED**
  3. Real match details and scorecards — **IMPLEMENTED AND VERIFIED**
  4. AI commentary (match-state fallback verified; live Gemini key pending authorization/rotation) — **IMPLEMENTED AND VERIFIED** *(fallback)* / **BLOCKED** *(live Gemini `AQ.` 53-char key not yet authorized for live probe)*
  5. Match winner prediction (`OPEN` / `LOCKED` / `COMPLETED` / duplicate `409` / demo isolation) — **IMPLEMENTED AND VERIFIED**
  6. Real-match leaderboard (`This Match` + `All Real Matches`) — **IMPLEMENTED AND VERIFIED** *(fixed in code & verified on PG `krikbuzz_test`; running PID `33628` still requires restart to clear live `500`/CORS)*
  7. Match-specific fan chat and moderation (`422` non-persistence verified) — **IMPLEMENTED AND VERIFIED**
  8. Rate limiting (`5 / 10s` → `429` + `Retry-After`) — **IMPLEMENTED AND VERIFIED** *(automated; not hammered in browser)*
  9. Analytics and fan charts (snapshot charts + real Fan Sentiment Poll) — **IMPLEMENTED AND VERIFIED**
  10. Demo Match Centre and simulator (`SIMULATED`, ball feed, predictions, chat, commentary, Ask AI) — **IMPLEMENTED AND VERIFIED**
  11. WebSocket updates and reconnect behavior (`/ws` replay + `/ws/live` isolated rooms) — **IMPLEMENTED AND VERIFIED**
  12. Responsive desktop (`1280px`) and mobile (`390px`) layout — **IMPLEMENTED AND VERIFIED**
- **Exact Automated Verification Results (Phase 5):**
  - Backend full `pytest -v` (incl. live **PostgreSQL `18.6`** on `krikbuzz_test`): **`64 passed, 0 failed, 0 skipped, 81 warnings in 99.71s`**
  - Frontend `npm run lint`: **`exit 0`**
  - Frontend `npm run typecheck`: **`exit 0`**
  - Frontend `npm test -- --run`: **`8/8 files, 54/54 tests passed`** (`exit 0`)
  - Frontend `npm run build` (Next.js `16.5.3` Turbopack): **`exit 0`**
- **Database & Security Verification (`krikbuzz_demo`):**
  - `alembic_version`: **`0004_real_match_commentary`** (strictly additive; no destructive migrations)
  - `users=6`, `external_matches=151` (`live=2`, `upcoming=59`, `completed=90`), `external_match_scorecards=2`, `external_match_commentary=4`, `external_match_predictions=1`, `external_match_chat_messages=1`
  - Demo data preserved & separate: `matches(slug='demo')=1`, `predictions=7`, `chat_messages=34`, `ball_events=8608`
  - `provider_usage_logs=13` (**0** CricketData calls made during Phase 5 automated checks)
  - `FRONTEND_SECRET_LEAKS=0` (`CRICKETDATA_API_KEY`, `GEMINI_API_KEY`, `SECRET_KEY` absent from `frontend/src` and `.next/static`)
- **Outstanding Issues:**
  1. Restart running FastAPI process (PID `33628`) in CMD so it loads the PostgreSQL `GET /api/live/leaderboard` fix (clearing the `500`/CORS console error on `/matches/live/*`), global timeout/cooldown reliability fixes, and `gemini_guard.py`.
  2. Live Gemini generation currently falls back to deterministic commentary/moderation/answers (`GEMINI_API_KEY` is a 53-char `AQ.` key; not yet authorized for a live probe against `generativelanguage.googleapis.com`).

---

### Final Sign-off Verification ✅
- **Running FastAPI PID `38396` verified with latest code:**
  - `GET /api/health` → `200 {"status":"ok"}`
  - `GET /api/live/status` → `200` (`enabled=True`, `daily_hits_used=13`, `daily_soft_limit=85`, `timeout_cooldown_active=False`)
  - **`GET /api/live/leaderboard` on `krikbuzz_demo` → `200`** (`source=real`, `rows=0`, `pending_predictions=1`) — PostgreSQL `DISTINCT` bug resolved!
  - `GET /api/live/matches/5a984dfc-...` & `/scorecard` → `200` (`provider_status=quota_exhausted`, `stale=True`, `from_cache=True`, cached scorecard intact)
  - `GET /api/live/matches/5a984dfc-.../commentary` → `200` (`available=True`, `provider_used=fallback`, `refreshed=False`, `entries=1`)
  - Predictions verified: upcoming `17657884-...` → `OPEN` (`total=1`), live `5a984dfc-...` → `LOCKED`, completed `90368449-...` → `COMPLETED`
  - `GET /api/live/matches/17657884-.../leaderboard` → `200` (`rows=0`, `pending_predictions=1`)
  - `GET /api/matches/demo` → `200` (`id=146`, `slug=demo`, `status=live`)
- **Final browser sign-off (`http://localhost:3000`, host-verified origin):**
  - `/matches/live/5a984dfc-...`: `LIVE`, `REAL • CRICKETDATA`, `CACHED • QUOTA LIMIT`, `Last updated:`, grounded `Match-State Commentary (Fallback)`, `LOCKED` predictions, `All Real Matches` leaderboard (`1 prediction(s) waiting for a verified completed match result.`)
  - `/matches/live/17657884-...`: `OPEN` (`Perth Scorchers` / `Sydney Thunder`), `This Match` leaderboard (`1 prediction(s) waiting...`)
  - `/matches/live/90368449-...`: `COMPLETED` predictions
  - `/matches/demo`: `SIMULATED`, live scoreboard & ball feed intact
  - **Console errors: `0` | CORS errors: `0` | HTTP ≥ 400 errors: `0`**
- **Quota & security:** `provider_usage_logs` remained strictly **`13`** (**0** outbound CricketData calls during sign-off), `FRONTEND_SECRET_LEAKS=0`.
- **Optional item:** Live **Gemini** text generation (`AQ.` 53-char key in `backend/.env`) remains **optional / unavailable** without a live probe or AI Studio `AIza...` key; grounded deterministic fallback is active and verified for commentary, Ask the Match, and moderation.

---

## Status
**FINAL ENHANCEMENT & VERIFICATION COMPLETE.** All core and additive features (G1 Redis pub/sub scaling, G2 AI innings summary, Bonus A wicket alerts, Bonus B offline PWA shell/banner, Bonus C Voice Ask the Match) are implemented and verified. Backend **`71/71`** tests pass (incl. live **PostgreSQL `18.6`** on `krikbuzz_test`, 50-client WS load test, Redis G1, and Innings Summary G2); frontend **`9/9` files / `58/58`** tests pass (`lint`, `typecheck`, and Next.js `16.5.3` Turbopack production build all exit `0`). Database at **`0005_innings_summary (head)`** (`provider_usage_logs` `hits_count=13`, `FRONTEND_SECRET_LEAKS=0`).

### Final Enhancement & Verification Task Results ✅
- **Migration:** `0005_innings_summary` (`0004_real_match_commentary -> 0005_innings_summary`, strictly additive table `innings_summaries`, unique `(match_id, innings)`).
- **Backend full suite (`pytest -v -s`):** **`71 passed, 0 failed, 0 skipped, 82 warnings in 127.76s`**
  - **50-client WebSocket load test (`test_ws_load_50_clients.py`):** `clients=50 balls=25 deliveries=1125 failures=0 replay_ok=5/5 p50=20.01ms p95=60.92ms max=71.92ms throughput=10108 ev/s` (SLA `< 1000ms` passed).
  - **G1 Redis pub/sub scaling (`test_redis_scaling_g1.py`):** `2/2 passed` (two-instance relay, no echo dup, room broadcast, disabled when `REDIS_URL` unset, graceful disconnect handling).
  - **G2 AI innings summary (`test_innings_summary_g2.py`):** `1/1 passed` (3 verified highlights, idempotent, separate from `ball_commentary`, REST `GET /api/matches/{ref}/innings-summary`, validator checks, mocked Gemini + fallback).
  - **PostgreSQL `18.6` integration (`test_postgres_integration.py` on `krikbuzz_test`):** passed with `0005_innings_summary` upgrade.
- **Frontend verification:**
  - `npm run lint`: **`0` errors, `0` warnings (`exit 0`)**
  - `npm run typecheck`: **`0` errors (`exit 0`)**
  - `npm test`: **`9/9` files, `58/58` tests passed (`exit 0`)** (incl. 4 new tests in `src/__tests__/bonusAndSummary.test.tsx`)
  - `npm run build` (Next.js `16.5.3` Turbopack): **`exit 0`** (7 routes)
- **Database preservation & security (`krikbuzz_demo`):**
  - `alembic_version=0005_innings_summary`, `users=7`, `external_matches=151`, `external_match_scorecards=3`, `external_match_commentary=4`, `external_match_predictions=1`, `external_match_chat_messages=1`, `predictions=7`, `chat_messages=34`, `ball_events=9942`, `ball_commentary=9942`, `innings_summaries=0`
  - `provider_usage_logs`: `usage_date=2026-12-27, hits_count=13` (**0** outbound CricketData calls)
  - `FRONTEND_SECRET_LEAKS=0`
- **Documentation updated:** `README.md`, `DEMO_GUIDE.md`, `IMPLEMENTATION_PROGRESS.md`.
- **Remaining operational notes:**
  - Restart the local FastAPI process on port `8000` so it serves the new `GET /api/matches/{match_ref}/innings-summary` route and initializes `redis_pubsub.py`.
  - No live Redis server is installed locally (G1 verified with automated fake-Redis 2-instance tests).
  - Live Gemini (`gemini-3.8-flash`) was not hammered during `429`/timeout cooldown; grounded deterministic fallbacks remain active and verified.
  - CricketData daily quota (`hits_count=13` / account limit exhausted) prevented new outbound fetches; cached fixtures remain intact.

---

### Final Real Match Centre Feature Parity Fix ✅
- **Root-cause audit of all 3 cached CricketData scorecards (`krikbuzz_demo`):**
  - `bbb_enabled=False` across all `151` real matches; zero `over_by_over` and zero `fow` / `fallOfWickets` payloads supplied.
  - `extras={}` and `totals={}` in all 3 cached scorecards (previously `extras_total` silently returned `0` instead of `None`).
  - **Bug fixed:** Provider supplies `"dismissal-text"` on every batter, whereas `RealMatchView.tsx` previously read `"dismissal-info"`, hiding all real dismissals.
- **Fixes verified:**
  - `backend/services/real_match_centre.py`: `extras_total` now returns `None` when no numeric `extras.total` exists; optional verified `overs_by_inning` parsing added (returns `[]` / `over_by_over_available=False` when absent).
  - `frontend/src/types/live.ts`: added `"dismissal-text"`, `wd`/`nb`, FOW types, and `overs_by_inning`.
  - `frontend/src/components/match/real/RealMatchPanels.tsx`: `RealCommentaryPanel` (count badge, `LATEST` highlight, newest-first scrollable history, `REAL DELIVERY COMMENTARY` / `AI MATCH-STATE (GEMINI)` / `MATCH-STATE (FALLBACK)` badges, preserved `Refresh Commentary` button) and `RealAnalyticsPanel` (innings selector, dedicated `Runs per over` / `Cumulative runs` honest unavailable-data states, snapshot charts, `N/A` when `extras_total === null`).
  - `frontend/src/components/match/RealMatchView.tsx`: scorecard innings selector, fixed `dismissal-text`, `N/A` for missing batter/bowler stats, bowler `wd`/`nb`, `Extras` row (`N/A` when missing), `Fall of wickets` section (honest unavailable state when absent), fallback totals from verified `score_json`, `data-testid="real-tab-*"` on all 9 tabs.
- **Exact Automated Verification Results:**
  - Backend full `pytest -v` (incl. live PG `18.6` `krikbuzz_test`): **`72 passed, 0 failed, 0 skipped in 99.60s`**
  - Frontend `npm run lint`: **`0` errors, `0` warnings (`exit 0`)**
  - Frontend `npm run typecheck`: **`0` errors (`exit 0`)**
  - Frontend `npm test`: **`10/10` files, `61/61` tests passed (`exit 0`)**
  - Frontend `npm run build` (Next.js `16.5.3` Turbopack): **`exit 0`** (7 routes)
- **Browser verification (`http://localhost:3000/matches/live/5a984dfc-...`, host-verified origin):**
  - Desktop (`1280x800`) & Mobile (`390x844`): **0 console errors, 0 CORS errors, 0 HTTP ≥ 400 errors** across 25 requests. All 9 tabs accessible, wrapped cleanly on mobile with zero page overflow, Scorecard `dismissal-text`/`Extras`/`wd`/`nb`/FOW/innings filter verified, AI Commentary `2 snapshot(s)`/`LATEST`/`Fallback` verified, Analytics honest unavailable over charts verified. Note: FastAPI `:8000` must be restarted to show `Extras: N/A` instead of `0` on the Analytics snapshot card (and serve `/innings-summary`).

---

## Remaining Issues / Implementation Matrix
- **Implemented & automated-tested:** Auth/RBAC, canonical event-sourced scoring, demo simulator, WebSocket replay & 50-client in-process load test, predictions & leaderboards (demo + real), fan chat moderation (`422`) & rate limit (`429`), real-match cache/timeout/cooldown reliability, AI commentary/Ask/moderation fallback + Gemini guard/parser, optional Redis pub/sub bridge (mock-tested), AI innings summaries (`0005_innings_summary`), opt-in wicket alerts, offline PWA shell/banner, Voice Ask fallback, `Permissions-Policy: microphone=(self)`.
- **Verified locally on PostgreSQL `18.6`:** `krikbuzz_demo` & isolated `krikbuzz_test` configured in `backend/.env` and migrated cleanly to **`0005_innings_summary (head)`**. (`postgres:16-alpine` Docker target is configured but not executed on this Windows 11 Home host.)
- **Implemented, NOT verified against live external infrastructure:**
  - Real Redis deployment (no Redis server installed locally; `test_redis_scaling_g1.py` uses fake Redis).
  - Live Gemini (`gemini-3.8-flash`) SLA/generation (deterministic fallback active & verified; not hammered during `429`/timeout cooldown).
  - CricketData ball-by-ball / over-by-over / FOW (`bbb_enabled=False` across all `151` cached matches; Free-tier daily quota exhausted at `hits_count=13`).
  - Live browser microphone capture (permission policy updated to `microphone=(self)`, unsupported/supported speech flows unit-tested).
  - Public production readiness (HTTPS, `HttpOnly` cookies, multi-process load test behind a real load balancer).
- **Operational note:** Restart the local FastAPI process on `:8000` so it serves `extras_total=None` on Analytics, `GET /api/matches/{match_ref}/innings-summary`, and the updated `Permissions-Policy: camera=(), microphone=(self), geolocation=()` header.
- **Minor upstream warning:** `python-jose` emits `datetime.utcnow()` deprecation warning inside `jose/jwt.py`.

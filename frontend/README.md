# Krikbuzz Live — Frontend

> **Every Ball. Every Fan. Every Moment.**

Next.js 14 App Router frontend for **Krikbuzz Live** (Phase 7: Foundation, Authentication & Matches Landing).

## Tech Stack
- Next.js 14 (App Router) + TypeScript (`strict: true`)
- Tailwind CSS
- Zustand
- Framer Motion
- React Hook Form + Zod
- Vitest + React Testing Library

## Setup (Windows PowerShell)

```powershell
cd D:\K\frontend
Copy-Item .env.local.example .env.local
npm install
npm run dev
```

The app runs on `http://localhost:3000` and talks to `NEXT_PUBLIC_API_BASE_URL` (default `http://localhost:8000`).

## Scripts
- `npm run dev` — Start local development server
- `npm run lint` — ESLint (`next/core-web-vitals` + `next/typescript`)
- `npm run typecheck` — `tsc --noEmit`
- `npm test` — Run Vitest + React Testing Library suite
- `npm run build` — Production build

## Environment Variables
| Variable | Required | Description |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | Optional (defaults to `http://localhost:8000`) | Base URL of the FastAPI backend |

Never place `GEMINI_API_KEY`, `SECRET_KEY`, database passwords, or other backend secrets in `.env.local` or any `NEXT_PUBLIC_*` variable.

## Authentication & Token Storage Strategy
The FastAPI backend currently issues a stateless HS256 JWT in the JSON response body (`POST /api/auth/login` and `POST /api/auth/signup`) and reads it from `Authorization: Bearer <token>`.

In Phase 7, the frontend stores `{ token, user }` in Zustand backed by `localStorage` (`krikbuzz_auth_v1`) and validates restored sessions against `GET /api/auth/me` on mount.

**Security limitation:** `localStorage` is **not** equivalent to `HttpOnly; Secure; SameSite` cookies because JavaScript running on the same origin can read it if an XSS vulnerability exists.

**Recommended minimal backend upgrade for production hardening:**
1. Set an `HttpOnly; SameSite=Lax; Secure` cookie (e.g., `kb_token`) in `/api/auth/login` and `/api/auth/signup`, plus a `POST /api/auth/logout` endpoint that clears it.
2. Update `backend/api/deps.py:get_current_user` to accept either the `Authorization: Bearer` header or the `kb_token` cookie, with `allow_credentials=True` on CORS for explicit origins only.
3. Add CSRF protection (`SameSite=Lax` + Origin check) for cookie-authenticated mutations.

## Implemented Routes (Phases 7–8)
- `/` — Product landing page (no fabricated scores/fixtures)
- `/login` — Email/password login (`POST /api/auth/login`)
- `/signup` — Fan-only signup (`POST /api/auth/signup`, no role selector)
- `/matches` — Protected matches list (`GET /api/matches`)
- `/matches/[id]` — Full Live Match Centre dashboard (Phase 8):
  - Single WebSocket hub (`/ws?matchId=<id>&since=<seq>`) with exponential backoff reconnect (`1s → 15s` max) and ball-sequence deduplication
  - Handles `ball`, `commentary`, `chat_message`, `leaderboard_update`, and `analytics_update`
  - Match header (score, wickets, overs, target, CRR/RRR, WS status badge, admin-only simulator trigger)
  - Full scorecard (batters, bowlers, extras, fall of wickets)
  - Ball-by-ball feed (current over strip + highlighted latest delivery)
  - Fan predictions (`0-5`, `6-10`, `11+`, server-enforced lock states) & live leaderboard
  - Moderated real-time fan chat (`422` moderation & `429` rate-limit handling, cursor pagination)
  - Async AI commentary & database-grounded Ask the Match Q&A
  - Recharts over-by-over & cumulative run charts, player stats tables, and heuristic win probability card

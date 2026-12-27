# Krikbuzz Live — Demo Guide

> **Every Ball. Every Fan. Every Moment.**

Use this concise walkthrough to demonstrate all working features of **Krikbuzz Live** end-to-end.

## Prerequisites
- Backend running on `http://localhost:8000` with PostgreSQL 16 migrated (`alembic upgrade head`).
- Optional admin account seeded via `python -m db.seed` using `ADMIN_EMAIL` / `ADMIN_PASSWORD` in `.env`.
- Frontend running on `http://localhost:3000`.

## Demo Sequence

1. **Open the application**
   - Navigate to `http://localhost:3000`.
   - Highlight the Krikbuzz Live branding, tagline, dark-navy + cricket-green design, and clean feature overview (no fabricated scores).

2. **Sign up or log in as a fan**
   - Open `/signup`, register a new fan account (no role selector is exposed — server strictly assigns `fan`).
   - Show automatic redirect to `/matches`.

3. **Open a live match**
   - On `/matches`, select the `demo` match card (live data fetched from `GET /api/matches`).
   - Confirm the WebSocket status badge displays **`LIVE`**.

4. **Show scorecard and ball-by-ball updates**
   - Point out the live score, wickets, overs, target/CRR/RRR, batting & bowling tables, extras, fall of wickets, and ball-by-ball feed.
   - Open the **Analytics** section (or tab on mobile) to show the Recharts runs-per-over bar chart, cumulative run line chart, player stats tables, and heuristic win-probability estimate card.

5. **Submit a prediction**
   - In **Next-over prediction**, pick a bucket (`0-5`, `6-10`, or `11+`) for the upcoming open over and submit.
   - Show your saved pick and explain that once the first ball of that over is bowled, the backend locks predictions (`LOCKED`) and auto-scores after over completion (`10` exact / `3` adjacent / `0` miss).

6. **Demonstrate fan chat & moderation**
   - Send a normal cricket message (e.g., `"What a cracking cover drive!"`) and confirm it broadcasts in real time.
   - Optionally send a blocked/abusive test string to demonstrate HTTP `422` moderation rejection (never persisted or broadcast) or send >5 messages in 10 seconds to demonstrate HTTP `429` rate limiting.

7. **Ask the Match AI**
   - Click a prompt chip such as *"What is the current score?"* or *"Who is batting?"* to show database-grounded answers.
   - Ask an out-of-scope question to demonstrate honest refusal (never invents stats).

8. **Open a second browser session (synchronized live test)**
   - Open an incognito window (or second browser) at `http://localhost:3000`, sign in as a second fan, and open `/matches/demo`.
   - Confirm new balls, commentary, chat messages, leaderboard updates, and analytics stay synchronized in both windows without refreshing.
   - Temporarily toggle offline mode in DevTools in one window, wait for 2+ deliveries, then go back online — verify missed balls replay in exact ascending sequence with zero duplicates.

9. **Log in as admin and start the simulator**
   - In an admin session, open `/matches/demo` and click **Start simulator**.
   - Show the idempotent response (`Simulator started` or `Already running`) and confirm a fan session cannot see the button and receives HTTP `403` if calling `POST /api/matches/demo/simulate` directly.

## Important Notes
- Never paste API keys, passwords, or JWT secrets into demo scripts or screenshots.
- Real matches (`/matches` → **Real Matches**) and simulated matches (**Live Demo** / `/matches/demo`, labeled **`SIMULATED`**) remain strictly separate.
- When `GEMINI_API_KEY` is unset, rate-limited (`429`), or times out, AI moderation, ball commentary, innings summaries (3 highlights), and Ask the Match operate using grounded deterministic fallbacks.
- **Optional evaluator highlights on `/matches/demo`:**
  - Click **Wicket alerts** in the Match Header to opt into deduplicated browser wicket notifications.
  - Complete an innings to view the **AI Innings Summary (3 Highlights)** card (stored separately from `ball_commentary`).
  - Use the microphone button in **Ask the Match** for Voice Ask (gracefully falls back to text if unsupported).
  - Toggle DevTools offline mode to view the **Offline PWA** banner displaying the last cached scorecard snapshot (explicitly labeled as not live).
- **Restart note for new routes:** Restart the local FastAPI process on port `8000` (`.\venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000`) to serve `GET /api/matches/{match_ref}/innings-summary` and load `redis_pubsub.py`.
- **Two-instance Redis scaling (G1):** Set `REDIS_URL=redis://localhost:6379/0` and launch two Uvicorn instances on ports `8000` and `8001` (documented in [README.md](./README.md)).

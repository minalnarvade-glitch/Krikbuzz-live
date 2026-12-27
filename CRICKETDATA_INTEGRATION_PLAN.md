# CricketData API (CricAPI) Integration Plan — KRIKBUZZ LIVE

> **Status:** PHASE 1 — INSPECT & PLAN ONLY (no application code, database, or `.env` changes made yet)
> **Provider:** CricketData.org (`https://api.cricapi.com/v1/`)
> **Official Docs:** https://cricketdata.org/how-to-use-cricket-data-api.aspx
> **Current Blocker:** `CRICKETDATA_API_KEY` is **not set** in `D:\K\backend\.env` (`CRICKETDATA_API_KEY_IN_ENV: False`).

---

## 1. Where the Existing Demo Match Comes From (Verified)

| Layer | Exact File & Lines | Responsibility |
|---|---|---|
| Demo teams & rosters | [`backend/services/simulator.py`](file:///D:/K/backend/services/simulator.py#L43-L82) | `_DEMO_TEAMS` hardcodes **Mumbai Strikers (`MBS`)** vs **Chennai Kings (`CHK`)** with 11 fictional players each. |
| Demo match creation | [`backend/services/simulator.py`](file:///D:/K/backend/services/simulator.py#L137-L160) | `_create_live_demo_match()` creates a `Match` row with `slug="demo"`, `match_type="T20"`, `overs=DEMO_DEFAULT_OVERS` (default `5`). |
| Startup auto-seed | [`backend/main.py`](file:///D:/K/backend/main.py#L33-L44) | `lifespan()` calls `ensure_demo_match(db)` and starts `demo_simulator` when `DEMO_SIMULATOR_ENABLED=true`. |
| API listing & sorting | [`backend/api/matches.py`](file:///D:/K/backend/api/matches.py#L42-L93) | `GET /api/matches` excludes `demo-archive-%` rows and sorts `slug == "demo"` first. |
| Frontend Matches page | [`frontend/src/components/matches/MatchesView.tsx`](file:///D:/K/frontend/src/components/matches/MatchesView.tsx) | Fetches `GET /api/matches` and renders `MatchCard` items linking to `/matches/[public_id]`. |
| Frontend Match Centre | [`frontend/src/components/match/MatchCentreView.tsx`](file:///D:/K/frontend/src/components/match/MatchCentreView.tsx) | Loads match detail, balls, commentary, chat, leaderboard, stats, analytics, win probability, and pins follow-up calls + WS to integer `match.id`. |

**Critical Schema Finding:** The existing [`Match`](file:///D:/K/backend/db/models.py#L140-L170) table has constraints tailored to our scoring engine (`overs BETWEEN 1 AND 50`, `current_inning IN (1, 2)`, foreign keys to internal `teams` / `players`). Inserting real Test matches (4 innings, 90+ overs/day) or international squads directly into `matches` would violate constraints and pollute internal scoring tables.

---

## 2. Architecture: Clear Separation Between REAL and DEMO Matches

Keep all **12 existing core tables completely untouched** for our internal simulator/scoring engine (`source: "demo"`), and add a dedicated, read-optimized **external provider cache layer** (`source: "real"`):

```text
CricketData API (https://api.cricapi.com/v1/)
   └── [Backend-only] services/cricketdata_client.py   (CRICKETDATA_API_KEY, timeout, retry, quota guard)
          └── services/external_matches_service.py     (polling / TTL cache / normalization)
                 └── PostgreSQL additive tables:
                       - external_matches              (metadata + live score summary + raw JSON snapshot)
                       - external_match_scorecards     (cached scorecard JSON + synced_at)
                 └── REST API: /api/live/... (or /api/real-matches/...)

Existing Simulator & Scoring Engine (PRESERVED 100%)
   └── matches, ball_events, predictions, chat_messages, ball_commentary
   └── REST API: /api/matches/... (demo mode, untouched contracts)
   └── WebSocket: /ws?matchId=<id>&since=<seq>
```

**Why separate tables + dedicated routes?**
1. Zero risk to existing users, `demo` matches, `ball_events`, predictions, chat, commentary, analytics, or our 41 passing backend tests.
2. Naturally supports **Test matches (4 innings)**, **ODI**, **T20**, **T10**, abandoned/no-result/rain-delay states, and external string UUIDs without violating `CHECK (overs BETWEEN 1 AND 50)` or `CHECK (current_inning IN (1, 2))`.
3. Every response clearly includes `source: "real"` or `source: "demo"` so the UI never confuses simulated data with real fixtures.

---

## 3. Environment & Security Configuration (Backend-Only)

Add to `D:\K\backend\.env` (and placeholders to `.env.example`) **during implementation only**:

```env
CRICKETDATA_API_KEY=your-cricketdata-api-key-here
CRICKETDATA_BASE_URL=https://api.cricapi.com/v1
CRICKETDATA_ENABLED=true
CRICKETDATA_TIMEOUT_SECONDS=8.0
CRICKETDATA_LIST_TTL_SECONDS=120
CRICKETDATA_MATCH_TTL_SECONDS=60
CRICKETDATA_SCORECARD_TTL_SECONDS=90
CRICKETDATA_DAILY_SOFT_LIMIT=85
```

**Security rules:**
- `CRICKETDATA_API_KEY` lives **only** in `backend/.env` — never in `frontend/.env.local`, `NEXT_PUBLIC_*`, API responses, logs, exceptions, or Git.
- Strip `apikey` from **all** provider JSON responses before storing in DB or returning to clients (CricketData echoes `"apikey": "..."` in its JSON envelope!).
- Use `httpx` with query params redaction in error handlers so URLs containing `?apikey=...` are never logged.

---

## 4. CricketData Endpoint Mapping & Field Coverage

| CricketData Endpoint | Query Params | Krikbuzz Live Backend Endpoint | Purpose & Verified Key Fields |
|---|---|---|---|
| `GET /v1/currentMatches` | `apikey`, `offset=0` | `GET /api/live/matches?status=live\|upcoming\|completed` | Active/recent matches: `id` (UUID), `name`, `matchType`, `status`, `venue`, `date`, `dateTimeGMT`, `teams[]`, `teamInfo[{name,shortname,img}]`, `score[{r,w,o,inning}]`, `series_id`, `fantasyEnabled`, `bbbEnabled`, `hasSquad`, `matchStarted`, `matchEnded`. |
| `GET /v1/matches` | `apikey`, `offset=0` | `GET /api/live/matches?include_upcoming=true` | Broader paginated fixture list (25/page) for upcoming & recently completed matches. |
| `GET /v1/match_info` | `apikey`, `id=<uuid>` | `GET /api/live/matches/{external_id}` | Match metadata: teams, `score[]`, `tossWinner`, `tossChoice`, `matchWinner`, `matchStarted`, `matchEnded`, `status`, `venue`. |
| `GET /v1/match_scorecard` | `apikey`, `id=<uuid>` | `GET /api/live/matches/{external_id}/scorecard` | Detailed innings scorecard (`batting[]`: `batsman`, `dismissal-info`, `r`, `b`, `4s`, `6s`, `sr`; `bowling[]`: `bowler`, `o`, `m`, `r`, `w`, `eco`; `extras`; `totals`). **Plan/coverage dependent.** |

**Status classification logic (normalized server-side):**
- `LIVE`: `matchStarted == true && matchEnded == false`
- `COMPLETED`: `matchEnded == true`
- `UPCOMING`: `matchStarted == false && matchEnded == false`

**Coverage flags stored per match (never guessed):**
- `fantasy_enabled`: from `fantasyEnabled`
- `bbb_enabled`: from `bbbEnabled` (ball-by-ball coverage — frequently `false`!)
- `has_squad`: from `hasSquad`
- `has_scorecard`: `true` only once `match_scorecard` returns non-empty `scorecard[]`

---

## 5. Polling, Caching, Rate Limits & Error Handling

> **Free-tier quota constraint:** CricketData's Lifetime Free plan allows **100 hits/day** across all endpoints, data lags by a few minutes, and heavy use of Fantasy/Scorecard/Ball-by-Ball endpoints can trigger restrictions or require paid plans (starting at Plan S: 2,000 hits/day).

**Safe backend strategy:**
1. **Cache-first reads (never hit provider per browser tab):** All connected users read from PostgreSQL cache tables.
2. **Stale-while-revalidate TTLs:**
   - Match list (`currentMatches`): default `120s` TTL (even longer on Free tier if desired, e.g., `600s`–`900s`).
   - Match info (`match_info`): `60s` TTL when `LIVE`, `3600s`+ when `COMPLETED` (immutable once ended!).
   - Scorecard (`match_scorecard`): fetched **on-demand only** when a user opens that match, cached `90s` when `LIVE`, permanently cached when `COMPLETED`.
3. **Single-flight lock:** `asyncio.Lock` per endpoint/match ID prevents thundering-herd duplicate requests when 20 users open the same match simultaneously.
4. **Daily soft-limit tracker:** Persist/count daily provider hits (UTC date) and stop outbound calls once `CRICKETDATA_DAILY_SOFT_LIMIT` (e.g., `85/100`) is reached — serve cached data with `stale: true` and `quota_exhausted: true` instead of burning the quota.
5. **Graceful errors:** Distinguish `missing_api_key` (`503`), provider timeout (`504` / fallback to cached data), invalid key / provider `status: "failure"` (`502` with sanitized message), and `rate_limited` (`429`).

---

## 6. Additive Database Impact (PostgreSQL 18.6)

New Alembic migration (`0002_external_matches.py`) — **strictly additive**, zero changes to existing 12 tables:

1. **`external_matches`:**
   - `id` (PK int), `provider` (`"cricketdata"`), `external_id` (`VARCHAR(80)`, unique w/ `provider`), `series_id`, `name`, `match_type`, `status_text`, `normalized_status` (`live`/`upcoming`/`completed`), `venue`, `start_time_gmt`, `teams_json` (`JSON`), `team_info_json` (`JSON`), `score_json` (`JSON`), `toss_winner`, `toss_choice`, `match_winner`, `fantasy_enabled`, `bbb_enabled`, `has_squad`, `has_scorecard`, `match_started`, `match_ended`, `raw_payload` (`JSON`, **apikey stripped!**), `last_synced_at`, `created_at`, `updated_at`.
   - Indexes: `(provider, external_id)` unique, `(normalized_status, start_time_gmt)`.
2. **`external_match_scorecards`:**
   - `id` (PK int), `external_match_id` (FK → `external_matches.id` ON DELETE CASCADE, unique), `scorecard_json` (`JSON`), `fetched_at`.
3. **`provider_usage_logs` (optional lightweight counter):**
   - `provider`, `usage_date` (DATE), `hits_count` (INT) — unique `(provider, usage_date)` so quota tracking survives restarts!

---

## 7. Honest Feature Compatibility Matrix (REAL vs DEMO)

| Feature | DEMO Matches (`source: "demo"`) | REAL Matches (`source: "real"`, CricketData) |
|---|---|---|
| Match listings & scores | ✅ Full | ✅ Supported (`currentMatches` / `matches`) |
| `LIVE` / `UPCOMING` / `COMPLETED` filters | ✅ Single live match | ✅ Full |
| Scorecard (batting/bowling/extras) | ✅ Derived from `ball_events` | ⚠️ Supported via `match_scorecard` **if provider plan & match include it** |
| Real-time `<1s` WebSocket ball pushes | ✅ Native `/ws` | ❌ **Not guaranteed** (Free/lower tiers lag minutes; use snapshot polling/SSE/WS `match_update`) |
| Ball-by-ball feed & AI ball commentary | ✅ Full | ❌ **Unavailable** unless `bbbEnabled == true` **and** paid/permitted ball-by-ball feed is active |
| Next-over predictions (`0-5`/`6-10`/`11+`) & auto-scored leaderboard | ✅ Full | ❌ **Hidden/disabled** for real matches until verified ball-by-ball + legal-ball data exists (never fake over scoring!) |
| Fan chat & AI moderation | ✅ Full | 🟡 **Supported cleanly** only after adding an isolated `external_match_chat_messages` table (or separate nullable FK) in a later sub-phase |
| Ask the Match | ✅ Grounded in `ball_events` | 🟡 **Metadata/scorecard Q&A only** (must explicitly say ball-by-ball is unavailable) |
| Win probability heuristic | ✅ 2nd-innings chase | 🟡 **Limited** (only if overs format & target are deterministically derivable from scorecard; otherwise `available: false`) |
| Over-by-over Recharts graphs | ✅ Full | ❌ **Hidden** when no over-by-over/ball-by-ball feed exists |

---

## 8. Frontend Changes Plan

1. **`/matches` page (default = REAL matches):**
   - Show tab/filter bar: **`LIVE`**, **`UPCOMING`**, **`COMPLETED`**, plus a clear **`Demo Mode`** toggle/tab (or link to `/matches?mode=demo` / `/demo`).
   - Each card displays a subtle badge (`REAL` vs `DEMO`), team flags/icons when `teamInfo[].img` is present (with fallback abbreviations), match type, venue, start time, innings scorelines (`r/w (o ov)`), and status text.
   - Empty state when `CRICKETDATA_API_KEY` is unconfigured or daily quota reached (never substitute fake matches silently — offer a clear button to switch to **Demo Mode**!).
2. **`/matches/live/[externalId]` (new REAL Match Centre route):**
   - Clean scoreboard header (teams, score per innings, toss, venue, status, `Last updated X ago` + manual Refresh respecting backend TTL).
   - Scorecard tab (batting, bowling, extras — honest message if unavailable on current match/plan).
   - Clear badge/notice showing which features are **active** vs **unavailable** for that match (e.g., *"Ball-by-ball predictions and live commentary are available in Demo Mode or for matches with verified ball-by-ball coverage."*).
3. **`/matches/demo` & `/matches/[id]` (PRESERVED):**
   - Existing simulator Match Centre remains 100% intact for demonstrating real-time WebSocket replay, predictions, leaderboard, chat, AI commentary, Ask Match, and analytics!

---

## 9. Implementation Phases (After Approval)

| Phase | Scope | Exit Gate |
|---|---|---|
| **A. Provider Client & Schema** | `0002_external_matches.py` migration, `services/cricketdata_client.py`, `services/external_matches_service.py`, `apikey` stripping, quota tracker, single-flight cache. | Unit tests with mocked `httpx` responses (valid, empty, failure, timeout, quota exhausted, `apikey` never leaked) + PG migration check. |
| **B. REST Endpoints** | `/api/live/matches`, `/api/live/matches/{external_id}`, `/api/live/matches/{external_id}/scorecard`, optional `/api/live/status` (remaining soft quota, never the key). | Backend tests passing; existing 41/41 tests untouched and green. |
| **C. Frontend Real Matches & Live Match View** | Update `/matches` default to REAL matches with `LIVE`/`UPCOMING`/`COMPLETED` + `Demo Mode` switch; create `/matches/live/[externalId]`. | Vitest + lint + typecheck + `next build` green; real browser check with live `CRICKETDATA_API_KEY` (if provided). |
| **D. Optional Real-Match Chat** *(optional)* | Isolated `external_match_chat_messages` reusing existing moderation & 5/10s rate limiter. | Integration + browser tests green. |

---

## 10. Testing Plan
- **Mocked provider unit tests:** envelope parsing, `LIVE`/`UPCOMING`/`COMPLETED` classification, `apikey` stripping, timeout/HTTP failure fallback to cached DB rows, single-flight deduplication, daily quota soft-limit enforcement, missing key (`503`).
- **PostgreSQL 18.6 integration tests (`krikbuzz_test` only):** additive migration `0002_external_matches`, upsert idempotency, scorecard caching, existing 41/41 regression green.
- **Live provider verification (once `CRICKETDATA_API_KEY` is added locally):** verify 1–3 controlled real calls against `currentMatches`, `match_info`, and `match_scorecard` without exceeding free-tier quota.
- **Frontend tests:** `REAL` vs `DEMO` tabs, `LIVE`/`UPCOMING`/`COMPLETED` filters, missing-key/empty/stale states, real Match Centre scorecard rendering & honest feature-unavailable messaging.

---

## 11. Blockers & Decisions Needed Before Implementation
1. **`CRICKETDATA_API_KEY` is not yet configured** in `D:\K\backend\.env` (we can still build & test Phase A–C with mocked provider payloads, then live-verify once you add your key locally).
2. **Provider plan confirmation:** Let us know if you are on the **Lifetime Free plan (100 hits/day)** or a **paid tier** (determines safe cache TTLs and whether `match_scorecard` / `match_bbb` should be enabled by default).
3. **Scope confirmation:** Should Phase C also include **fan chat on real matches** (small additive table) or keep real matches read-only (listings + match details + scorecard) first?
4. **Demo Mode UX:** Keep Demo Mode accessible via a **`Demo Mode` tab on `/matches`** (recommended) and keep `/matches/demo` URL working unchanged.

*No application code, `.env` files, or databases were modified in Phase 1. Reply with your approval and preferences above to start Phase A.*

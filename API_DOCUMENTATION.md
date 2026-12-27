# API DOCUMENTATION — KRIKBUZZ LIVE

> **Base URL:** `http://localhost:8000`
> **WebSocket URL:** `ws://localhost:8000`
> **Match References:** Every `{match_ref}` endpoint accepts either the public slug **`demo`** or an integer match ID (e.g., `1`).
> **Auth Header:** `Authorization: Bearer <jwt_token>`

---

## 1. Health Endpoints

### `GET /api/health` *(Required Round 2 Contract)*
**Response `200 OK`:**
```json
{ "status": "ok" }
```

### `GET /api/health/db`
**Response `200 OK`:**
```json
{ "status": "ok", "database": "connected" }
```

---

## 2. Authentication Endpoints

### `POST /api/auth/signup` *(Public — Always Creates `fan`)*
Any client-supplied `role` field is **ignored**.

**Request:**
```json
{
  "email": "fan@example.com",
  "password": "StrongPassword123",
  "name": "Test Fan"
}
```
**Response `201 Created`:**
```json
{
  "token": "<jwt>",
  "user": {
    "id": 1,
    "name": "Test Fan",
    "email": "fan@example.com",
    "role": "fan"
  }
}
```
**Errors:** `409` duplicate email · `422` missing/invalid fields.

---

### `POST /api/auth/login`
Case-insensitive email lookup.

**Request:**
```json
{
  "email": "fan@example.com",
  "password": "StrongPassword123"
}
```
**Response `200 OK`:**
```json
{
  "token": "<jwt>",
  "user": {
    "id": 1,
    "name": "Test Fan",
    "email": "fan@example.com",
    "role": "fan"
  }
}
```
**Errors:** `401` invalid credentials · `422` missing fields.

---

### `GET /api/auth/me` *(Authenticated)*
Returns the current user's profile from the JWT. Returns `401` if unauthenticated.

---

## 3. Matches & Live Ball History

### `GET /api/matches`
Returns active/non-archived matches (live `demo` match listed first) with current scoreboard summaries.

### `GET /api/matches/{match_ref}`
Returns full match snapshot: `id`, `slug`, `public_id`, `team_a`, `team_b`, `batting_team`, `bowling_team`, `current_inning`, `runs`, `wickets`, `current_overs`, `legal_balls`, `run_rate`, `target`, `status`, `match_state`, `result`, `progress` (`striker_name`, `non_striker_name`, `bowler_name`, `current_over`, `current_ball`), `scorecard`, `fall_of_wickets`.

**Errors:** `404` match not found.

---

### `GET /api/matches/{match_ref}/balls?since={seq}` *(Required Round 2 Contract)*
- `since`: non-negative integer (default `0`).
- Returns all persisted balls with `sequence_number > since`, strictly ordered `sequence_number ASC`.

**Response `200 OK`:**
```json
{
  "balls": [
    {
      "type": "ball",
      "seq": 11,
      "match_id": 1,
      "innings": 1,
      "over": 1,
      "ball": 5,
      "runs": 4,
      "extra_runs": 0,
      "total_runs": 4,
      "is_legal": true,
      "is_wicket": false,
      "dismissal_type": null,
      "extras": { "type": "none", "wide": false, "no_ball": false, "bye": false, "leg_bye": false, "extra_runs": 0 },
      "wickets": 0,
      "score": "16/0",
      "overs": "1.5",
      "batsman_id": 1,
      "batsman_name": "Rohit Verma",
      "non_striker_id": 2,
      "non_striker_name": "Aarav Mehta",
      "bowler_id": 18,
      "bowler_name": "Deepak Krishnan",
      "timestamp": "2026-12-26T08:00:00+00:00"
    }
  ]
}
```
**Errors:** `404` match not found · `422` negative/invalid `since`.

---

### `POST /api/matches/{match_ref}/simulate` *(Admin-only)*
Starts or resumes the continuous simulator for the match without spawning duplicate tasks.

**Auth:** `401` unauthenticated · `403` fan role · `404` match not found.
**Response `200 OK`:**
```json
{
  "status": "started",
  "running": true,
  "match_id": 1,
  "slug": "demo",
  "public_id": "demo",
  "interval_seconds": 2.5,
  "holds_leader_lock": true
}
```

---

## 4. Realtime WebSocket

### `WS /ws?matchId={match_ref}&since={seq}` *(Required Round 2 Contract)*
1. Subscribes client to match **before** fetching historical balls (prevents replay/live gaps).
2. Replays persisted balls with `sequence_number > since` in ascending `seq` order.
3. Flushes buffered live events deduplicated by `seq > last_sent_seq`.
4. Streams live events in real time:
   - **`ball`**: exact same payload shape as `GET /balls`, always includes `"type": "ball"` and integer `"seq"`.
   - **`commentary`**: `{"type": "commentary", "commentary": {"id", "ball_event_id", "sequence_number", "innings", "text", "created_at"}}`.
   - **`chat_message`**: `{"type": "chat_message", "message": {"id", "match_id", "user_id", "name", "text", "created_at"}}`.
   - **`leaderboard_update`**: `{"type": "leaderboard_update", "match_id", "innings", "over"}`.
5. Responds `"pong"` to client `"ping"` heartbeats. Closes slow consumers (`queue > 256`) with code `1013`.

---

## 5. Fan Predictions & Leaderboard

### `POST /api/matches/{match_ref}/predictions` *(Fan-only)*
**Request:**
```json
{
  "innings": 1,
  "over": 3,
  "bucket": "6-10"
}
```
- Allowed buckets: `"0-5"`, `"6-10"`, `"11+"`.
- `over` is 0-indexed (`3` = 4th over).
- Locked as soon as **any** delivery (including wides/no-balls) is recorded in that over.
- Scoring: exact bucket = **10 pts**, adjacent = **3 pts**, otherwise = **0 pts**.

**Errors:** `401` unauth · `403` non-fan · `409` duplicate or locked/completed over · `422` invalid bucket/innings/over.

### `GET /api/matches/{match_ref}/predictions/status?innings={1|2}&over={0+}`
Returns `OPEN` / `LOCKED` / `COMPLETED` / `SCORED` window status plus **only** the requesting user's own prediction (if authenticated).

### `GET /api/matches/{match_ref}/leaderboard` *(Public)*
**Response `200 OK`:**
```json
{
  "leaderboard": [
    {
      "rank": 1,
      "name": "Fan One",
      "points": 30,
      "correct": 3,
      "adjacent": 0
    }
  ]
}
```
Sorted deterministically (`points DESC`, `correct DESC`, `adjacent DESC`, `name ASC`, `user_id ASC`). No emails exposed.

---

## 6. Fan Chat & AI Moderation

### `POST /api/matches/{match_ref}/chat` *(Fan-only)*
**Request:**
```json
{ "text": "What a cracking cover drive!" }
```
- Trimmed length: `1..500` chars.
- **Rate limit:** Max **5 messages per user per 10 seconds** globally (`429 Too Many Requests` + `Retry-After` header).
- **Moderation:** Abusive/threatening/hateful/PII/spam content rejected with **`422`**, never persisted publicly, never broadcast.
- **Response `201 Created`:** `{ "id", "match_id", "user_id", "name", "text", "created_at" }`.

### `GET /api/matches/{match_ref}/chat?limit=50&before={message_id}` *(Public)*
Returns latest approved messages in chronological (`ASC`) order: `{ "messages": [...], "has_more": bool, "next_before": int|null }`.

---

## 7. AI Ball Commentary & Ask the Match

### `GET /api/matches/{match_ref}/commentary?innings={1|2}&since={seq}&limit=50` *(Public)*
Returns completed commentary lines in chronological `sequence_number ASC` order:
```json
{
  "commentary": [
    {
      "id": 1,
      "ball_event_id": 101,
      "sequence_number": 25,
      "innings": 1,
      "text": "Four runs! Rohit Verma finds the boundary off Deepak Krishnan.",
      "status": "completed",
      "created_at": "2026-12-26T08:00:01+00:00"
    }
  ]
}
```

### `POST /api/matches/{match_ref}/ask` *(Fan-only)*
**Request:**
```json
{ "question": "Who scored the most runs in the first innings?" }
```
**Response `200 OK` (grounded):**
```json
{
  "answer": "Rohit Verma scored the most runs in innings 1 with 34 runs off 19 balls.",
  "sources": { "grounded": true, "innings": 1 }
}
```
**Response `200 OK` (refusal — unknown player, empty data, prompt injection, unsupported question):**
```json
{
  "answer": "I don't have enough verified match data to answer that question.",
  "sources": { "grounded": false, "reason": "unsupported_question" }
}
```
**Errors:** `401` unauth · `403` non-fan · `422` empty or `>300` chars.

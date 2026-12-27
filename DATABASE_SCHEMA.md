# DATABASE SCHEMA — KRIKBUZZ LIVE

> **Database:** PostgreSQL 16 (SQLAlchemy 2.0 Async + Alembic)
> **Design Pattern:** Normalized Relational Schema + Immutable Event-Sourced `ball_events`

---

## 1. Entity Relationship Diagram

```mermaid
erDiagram
    USERS ||--o{ MATCHES : "creates (admin)"
    USERS ||--o{ PREDICTIONS : "submits (fan)"
    USERS ||--o{ CHAT_MESSAGES : "posts (fan)"

    TEAMS ||--o{ PLAYERS : "rosters via team_players"
    TEAMS ||--o{ MATCHES : "team_a / team_b"

    MATCHES ||--o{ MATCH_PLAYERS : "playing XI"
    PLAYERS ||--o{ MATCH_PLAYERS : "participates"

    MATCHES ||--o{ INNINGS : "1 or 2"
    MATCHES ||--|| MATCH_PROGRESS : "live crease state"
    MATCHES ||--o{ BALL_EVENTS : "immutable deliveries"
    MATCHES ||--o{ PREDICTIONS : "over predictions"
    MATCHES ||--o{ CHAT_MESSAGES : "fan chat"
    MATCHES ||--o{ BALL_COMMENTARY : "commentary"

    BALL_EVENTS ||--o| BALL_COMMENTARY : "1-to-1"
    PLAYERS ||--o{ BALL_EVENTS : "batsman / bowler / non_striker / dismissed"
```

---

## 2. Tables, Columns, Constraints & Indexes

### 2.1 `users`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `INTEGER` | `PK`, autoincrement | Internal ID |
| `name` | `VARCHAR(100)` | `NOT NULL` | Public display name |
| `email` | `VARCHAR(120)` | `NOT NULL`, `UNIQUE`, indexed | Lowercased on save/login |
| `hashed_password` | `VARCHAR(255)` | `NOT NULL` | bcrypt (12 rounds, UTF-8 safe) |
| `role` | `ENUM('fan','admin')` | `NOT NULL`, default `'fan'` | Public signup **always** `'fan'` |
| `is_active` | `BOOLEAN` | `NOT NULL`, default `true` | Soft disable support |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | Timezone-aware UTC |

---

### 2.2 `teams` & `players` & `team_players`
- **`teams`**: `id (PK)`, `name (VARCHAR 100, NOT NULL)`, `short_name (VARCHAR 12, NOT NULL)`, `city (VARCHAR 100)`, `home_ground (VARCHAR 150)`, `created_at`.
- **`players`**: `id (PK)`, `name (VARCHAR 100, NOT NULL, indexed)`, `role (ENUM 'batsman','bowler','all_rounder','wicket_keeper')`, `batting_style`, `bowling_style`, `created_at`.
- **`team_players`**: `id (PK)`, `team_id (FK teams.id CASCADE)`, `player_id (FK players.id CASCADE)`, `jersey_number (INT)`, `batting_order (INT)`.
  - Constraint: `UNIQUE (team_id, player_id)`.

---

### 2.3 `matches`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Internal match ID |
| `slug` | `VARCHAR(64)` | `UNIQUE`, nullable, indexed | Public alias (e.g. `demo`, `demo-archive-<id>-<ts>`) |
| `team_a_id` | `INTEGER` | `FK teams.id`, `NOT NULL` | First team |
| `team_b_id` | `INTEGER` | `FK teams.id`, `NOT NULL` | Second team |
| `overs` | `INTEGER` | `NOT NULL`, `CHECK (overs BETWEEN 1 AND 50)` | Overs per innings (demo default: `5`) |
| `match_type` | `VARCHAR(20)` | `NOT NULL`, default `'T20'` | Display label |
| `venue` | `VARCHAR(200)` | nullable | Stadium name |
| `status` | `ENUM('scheduled','live','completed')` | `NOT NULL`, default `'scheduled'` | High-level status |
| `match_state` | `ENUM('scheduled','innings_1','innings_break','innings_2','completed')` | `NOT NULL` | Fine-grained lifecycle state |
| `batting_first_id` | `INTEGER` | `FK teams.id`, nullable | Swapped on demo rollover |
| `current_inning` | `INTEGER` | `NOT NULL`, default `1`, `CHECK (current_inning IN (1, 2))` | Active innings |
| `winner_id` | `INTEGER` | `FK teams.id`, nullable | Set on completion |
| `result` | `VARCHAR(255)` | nullable | e.g., `"Mumbai Strikers won by 12 runs"` |
| `created_by` | `INTEGER` | `FK users.id`, nullable | Admin creator |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |

---

### 2.4 `match_players`
- `id (PK)`, `match_id (FK matches.id CASCADE)`, `player_id (FK players.id)`, `team_id (FK teams.id)`, `batting_position (INT)`.
- Constraint: `UNIQUE (match_id, player_id)`.
- Index: `ix_match_players_match_team (match_id, team_id)`.

---

### 2.5 `innings`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | |
| `match_id` | `INTEGER` | `FK matches.id CASCADE`, `NOT NULL` | |
| `innings_number` | `INTEGER` | `NOT NULL`, `CHECK (innings_number IN (1, 2))` | |
| `batting_team_id` | `INTEGER` | `FK teams.id`, `NOT NULL` | Authoritative team attribution |
| `bowling_team_id` | `INTEGER` | `FK teams.id`, `NOT NULL` | |
| `target` | `INTEGER` | nullable | Set for innings 2 (`inn1_runs + 1`) |
| `is_completed` | `BOOLEAN` | `NOT NULL`, default `false` | Set on overs/all-out/target chased |

- Constraint: `UNIQUE (match_id, innings_number)`.

---

### 2.6 `match_progress` (Live Crease Singleton per Match)
- `match_id (PK, FK matches.id CASCADE)`
- `striker_id (FK players.id, nullable)`
- `non_striker_id (FK players.id, nullable)`
- `current_bowler_id (FK players.id, nullable)`
- `current_over (INT, NOT NULL, default 0)` — 0-indexed (`0` = 1st over)
- `current_ball (INT, NOT NULL, default 0)` — legal balls bowled in current over (`0..5`)

---

### 2.7 `ball_events` (Immutable Source of Truth)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `BIGINT` (`INTEGER` on SQLite) | `PK`, autoincrement | |
| `event_id` | `VARCHAR(36)` | `UNIQUE`, `NOT NULL` | UUID idempotency key |
| `match_id` | `INTEGER` | `FK matches.id CASCADE`, `NOT NULL` | |
| `sequence_number` | `INTEGER` | `NOT NULL` | Strictly increasing per match (`1, 2, 3...`) |
| `inning` | `INTEGER` | `NOT NULL`, `CHECK (inning IN (1, 2))` | |
| `over_number` | `INTEGER` | `NOT NULL`, `CHECK (over_number >= 0)` | 0-indexed over |
| `ball_number` | `INTEGER` | `NOT NULL`, `CHECK (ball_number >= 0)` | Legal ball number inside over |
| `batsman_id` | `INTEGER` | `FK players.id`, `NOT NULL` | Striker facing delivery |
| `non_striker_id` | `INTEGER` | `FK players.id`, nullable | Partner at non-striker end |
| `bowler_id` | `INTEGER` | `FK players.id`, `NOT NULL` | |
| `runs` | `INTEGER` | `NOT NULL`, default `0`, `CHECK (runs >= 0)` | Batter runs (or bye/leg-bye runs) |
| `extra_runs` | `INTEGER` | `NOT NULL`, default `0`, `CHECK (extra_runs >= 0)` | Penalty/wide/no-ball extras |
| `is_wide` | `BOOLEAN` | `NOT NULL`, default `false` | Illegal delivery |
| `is_no_ball` | `BOOLEAN` | `NOT NULL`, default `false` | Illegal delivery; triggers free-hit |
| `is_bye` | `BOOLEAN` | `NOT NULL`, default `false` | Legal; team extra only |
| `is_leg_bye` | `BOOLEAN` | `NOT NULL`, default `false` | Legal; team extra only |
| `is_legal_delivery` | `BOOLEAN` | `NOT NULL`, default `true` | `NOT (is_wide OR is_no_ball)` |
| `is_free_hit` | `BOOLEAN` | `NOT NULL`, default `false` | Only run-out allowed |
| `is_wicket` | `BOOLEAN` | `NOT NULL`, default `false` | |
| `dismissal_type` | `VARCHAR(30)` | nullable | `bowled`, `caught`, `lbw`, `run_out`, `stumped`, `hit_wicket` |
| `dismissed_player_id` | `INTEGER` | `FK players.id`, nullable | Exact player out (critical for run-outs) |
| `timestamp` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | Server UTC timestamp |

**Indexes & Constraints:**
- `UNIQUE (match_id, sequence_number)` (`uq_ball_events_match_seq`) — hard DB guarantee of no duplicate seq!
- `INDEX ix_ball_events_match_inning_over (match_id, inning, over_number)` — fast prediction locking & scoring.
- `INDEX ix_ball_events_batsman (batsman_id, match_id)` & `ix_ball_events_bowler (bowler_id, match_id)`.

---

### 2.8 `predictions`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | |
| `match_id` | `INTEGER` | `FK matches.id CASCADE`, `NOT NULL` | |
| `user_id` | `INTEGER` | `FK users.id CASCADE`, `NOT NULL` | Derived strictly from JWT |
| `innings` | `INTEGER` | `NOT NULL`, `CHECK (innings IN (1, 2))` | |
| `over_number` | `INTEGER` | `NOT NULL`, `CHECK (over_number >= 0)` | 0-indexed |
| `bucket` | `VARCHAR(10)` | `NOT NULL`, `CHECK (bucket IN ('0-5','6-10','11+'))` | |
| `actual_runs` | `INTEGER` | nullable | Team total (`SUM(runs + extra_runs)`) |
| `points` | `INTEGER` | nullable | `10` (exact) / `3` (adjacent) / `0` (miss) |
| `status` | `VARCHAR(20)` | `NOT NULL`, default `'pending'`, `CHECK (status IN ('pending','scored'))` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |
| `scored_at` | `TIMESTAMPTZ` | nullable | Set on scoring |

- Constraint: `UNIQUE (match_id, user_id, innings, over_number)`.
- Indexes: `ix_predictions_match_inn_over (match_id, innings, over_number)`, `ix_predictions_match_user (match_id, user_id)`.

---

### 2.9 `chat_messages`
- `id (PK)`, `match_id (FK matches.id CASCADE, NOT NULL)`, `user_id (FK users.id CASCADE, NOT NULL)`, `text (VARCHAR 500, NOT NULL)`, `moderation_status (VARCHAR 20, NOT NULL, default 'approved', CHECK IN ('approved','rejected'))`, `created_at (TIMESTAMPTZ, NOT NULL, default now())`.
- Only `approved` rows are inserted/exposed publicly.
- Indexes: `ix_chat_messages_match_id (match_id, id)`, `ix_chat_messages_match_created (match_id, created_at)`.

---

### 2.10 `ball_commentary`
- `id (PK)`, `match_id (FK matches.id CASCADE, NOT NULL)`, `ball_event_id (BIGINT, FK ball_events.id CASCADE, NOT NULL, UNIQUE)`, `sequence_number (INT, NOT NULL)`, `innings (INT, NOT NULL, CHECK IN (1,2))`, `commentary_text (TEXT, nullable)`, `provider (VARCHAR 20, NOT NULL, default 'fallback')`, `status (VARCHAR 20, NOT NULL, CHECK IN ('pending','completed','failed'))`, `created_at (TIMESTAMPTZ, NOT NULL, default now())`.
- Indexes: `ix_ball_commentary_match_inn_seq (match_id, innings, sequence_number)`.

---

## 3. Initial Alembic Migration Strategy
- Single clean baseline migration (`0001_initial_schema.py`) creating all 12 tables, enums, check constraints, unique constraints, and indexes.
- Subsequent schema changes will be strictly **additive** (never destructive).
- `alembic/env.py` loads `DATABASE_URL` dynamically from environment (`core/config.py`) — zero hardcoded URLs in `alembic.ini`.

/**
 * TypeScript types matching the actual FastAPI backend Pydantic schemas & responses.
 * Verified against backend/schemas/auth.py, backend/api/auth.py, and backend/api/matches.py.
 */

export type UserRole = "fan" | "admin" | (string & {});

export interface UserPublic {
  id: number;
  name: string;
  email: string;
  role: UserRole;
}

export interface AuthResponse {
  token: string;
  user: UserPublic;
}

export interface SignupPayload {
  name: string;
  email: string;
  password: string;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export interface TeamSummary {
  id: number;
  name: string;
  short_name: string;
  city: string | null;
}

export type MatchStatus = "scheduled" | "live" | "completed" | "abandoned" | (string & {});
export type MatchState =
  | "scheduled"
  | "innings_1"
  | "innings_break"
  | "innings_2"
  | "completed"
  | (string & {});

export interface MatchSummary {
  id: number;
  slug: string | null;
  public_id: string;
  team_a: TeamSummary | null;
  team_b: TeamSummary | null;
  overs: number;
  match_type: string;
  venue: string | null;
  status: MatchStatus;
  match_state: MatchState;
  current_inning: number;
  runs: number;
  wickets: number;
  current_overs: string;
  legal_balls: number;
  run_rate: number;
  target: number | null;
  result: string | null;
}

export interface ApiErrorDetail {
  loc?: Array<string | number>;
  msg?: string;
  type?: string;
}

export interface ApiErrorBody {
  detail?: string | ApiErrorDetail[];
  message?: string;
}

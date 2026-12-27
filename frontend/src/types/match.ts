/**
 * Strict TypeScript types matching the exact FastAPI backend payloads.
 * Verified against:
 * - backend/api/matches.py
 * - backend/services/scorecard.py
 * - backend/services/scoring_engine.py
 * - backend/services/predictions.py
 * - backend/services/chat.py
 * - backend/services/commentary.py
 * - backend/services/ask_match.py
 * - backend/services/analytics.py
 */

import type { MatchState, MatchStatus, TeamSummary } from "@/types/api";

export interface ExtrasSummary {
  total: number;
  wides: number;
  no_balls: number;
  byes: number;
  leg_byes: number;
}

export interface ScorecardBatter {
  player_id: number;
  name: string;
  runs: number;
  balls: number;
  fours: number;
  sixes: number;
  strike_rate: number;
  dismissed: boolean;
  dismissal_type: string | null;
  is_batting?: boolean;
  is_on_strike?: boolean;
}

export interface ScorecardBowler {
  player_id: number;
  name: string;
  overs: string;
  balls: number;
  runs_given: number;
  wickets: number;
  wides: number;
  no_balls: number;
  economy: number;
}

export interface PlayerStatsBowler {
  player_id: number;
  name: string;
  legal_balls: number;
  overs: string;
  runs_conceded: number;
  wickets: number;
  economy: number;
  maidens: number;
  wides: number;
  no_balls: number;
}

export interface FallOfWicket {
  wicket_number: number;
  score: number;
  overs: string;
  inning: number;
  batsman_id: number;
  batsman_name: string;
}

export interface InningsScorecard {
  batting_team_id: number | null;
  batting_team_name: string | null;
  bowling_team_id: number | null;
  bowling_team_name: string | null;
  total_runs: number;
  wickets: number;
  overs: string;
  legal_balls: number;
  current_run_rate: number;
  extras: ExtrasSummary;
  batsmen: ScorecardBatter[];
  bowlers: ScorecardBowler[];
  target?: number;
  runs_needed?: number;
  required_run_rate?: number;
}

export interface MatchProgress {
  current_over: number;
  current_ball: number;
  striker_id: number | null;
  non_striker_id: number | null;
  current_bowler_id: number | null;
  striker_name: string | null;
  non_striker_name: string | null;
  bowler_name: string | null;
  batting_team_id: number | null;
  bowling_team_id: number | null;
  innings_completed: boolean;
}

export interface MatchDetail {
  id: number;
  slug: string | null;
  public_id: string;
  team_a: TeamSummary | null;
  team_b: TeamSummary | null;
  batting_team: TeamSummary | null;
  bowling_team: TeamSummary | null;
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
  scorecard: {
    match_id: number;
    innings: Record<string, InningsScorecard | null>;
  };
  progress: MatchProgress;
  fall_of_wickets: {
    inning_1: FallOfWicket[];
    inning_2: FallOfWicket[];
  };
}

export interface BallExtras {
  type: "wide" | "no_ball" | "bye" | "leg_bye" | "none" | string;
  wide: boolean;
  no_ball: boolean;
  bye: boolean;
  leg_bye: boolean;
  extra_runs: number;
}

export interface BallEventPayload {
  type: "ball";
  seq: number;
  event_id: string;
  match_id: number;
  innings: number;
  over: number;
  ball: number;
  runs: number;
  extra_runs: number;
  total_runs: number;
  is_legal: boolean;
  is_free_hit: boolean;
  is_wicket: boolean;
  dismissal_type: string | null;
  dismissed_player_id: number | null;
  extras: BallExtras;
  wickets: number;
  score: string;
  overs: string;
  batsman_id: number;
  batsman_name: string | null;
  non_striker_id: number | null;
  non_striker_name: string | null;
  bowler_id: number;
  bowler_name: string | null;
  timestamp: string | null;
}

export type PredictionBucket = "0-5" | "6-10" | "11+";

export interface UserPredictionSummary {
  id: number;
  bucket: PredictionBucket;
  status: string;
  actual_runs: number | null;
  points: number | null;
}

export interface PredictionStatusResponse {
  match_id: number;
  public_id: string;
  innings: number;
  over: number;
  status: "OPEN" | "LOCKED" | "COMPLETED" | "SCORED" | string;
  is_open: boolean;
  over_started: boolean;
  over_completed: boolean;
  scored: boolean;
  legal_balls: number;
  recorded_balls: number;
  actual_runs: number | null;
  actual_bucket: PredictionBucket | null;
  user_prediction: UserPredictionSummary | null;
}

export interface PredictionSubmitResponse {
  id: number;
  match_id: number;
  public_id: string;
  innings: number;
  over: number;
  bucket: PredictionBucket;
  status: string;
}

export interface LeaderboardEntry {
  rank: number;
  name: string;
  points: number;
  correct: number;
  adjacent: number;
  total_predictions: number;
}

export interface ChatMessageItem {
  id: number;
  match_id?: number;
  user_id?: number;
  user_name: string;
  name: string;
  text: string;
  created_at: string | null;
}

export interface ChatHistoryResponse {
  messages: ChatMessageItem[];
  has_more: boolean;
  next_before: number | null;
}

export interface CommentaryItem {
  id: number;
  ball_event_id: number;
  sequence_number: number;
  innings: number;
  text: string;
  status?: string;
  created_at: string | null;
}

export interface AskMatchResponse {
  answer: string;
  sources?: {
    grounded?: boolean;
    innings?: number;
    reason?: string;
  };
}

export interface PlayerStatsInnings {
  batting_team_id?: number | null;
  batting_team_name?: string | null;
  bowling_team_id?: number | null;
  bowling_team_name?: string | null;
  batsmen: ScorecardBatter[];
  bowlers: PlayerStatsBowler[];
}

export interface PlayerStatsResponse {
  match_id: number;
  public_id: string;
  innings: Record<string, PlayerStatsInnings | null> | number;
  batsmen?: ScorecardBatter[];
  bowlers?: PlayerStatsBowler[];
  batting_team_name?: string | null;
  bowling_team_name?: string | null;
}

export interface OverBreakdownPoint {
  over: number;
  over_number: number;
  runs: number;
  wickets: number;
  legal_balls: number;
  cumulative_runs: number;
  run_rate: number;
  fours: number;
  sixes: number;
}

export interface BoundariesSummary {
  fours: number;
  sixes: number;
  total: number;
}

export interface InningsAnalytics {
  batting_team_name: string | null;
  total_runs: number;
  wickets: number;
  legal_balls: number;
  overs: string;
  current_run_rate: number;
  powerplay: {
    overs_limit: number;
    runs: number;
    wickets: number;
    legal_balls: number;
    run_rate: number;
  };
  boundaries: BoundariesSummary;
  extras: ExtrasSummary;
  overs_breakdown: OverBreakdownPoint[];
  fall_of_wickets: FallOfWicket[];
  target?: number;
  runs_needed?: number;
  required_run_rate?: number;
}

export interface MatchAnalyticsResponse {
  match_id: number;
  public_id: string;
  overs_per_innings: number;
  current_inning: number;
  status: string;
  innings: Record<string, InningsAnalytics | null>;
}

export interface WinProbabilityResponse {
  match_id: number;
  public_id: string;
  team_a_id: number;
  team_a_name: string;
  team_b_id: number;
  team_b_name: string;
  method: string;
  is_estimate: boolean;
  available: boolean;
  team_a_probability: number | null;
  team_b_probability: number | null;
  target?: number;
  runs_needed?: number;
  balls_remaining?: number;
  wickets_remaining?: number;
  reason?: string;
}

export interface AnalyticsUpdateSummary {
  total_runs: number;
  wickets: number;
  overs: string;
  current_run_rate: number;
  required_run_rate?: number | null;
  boundaries: BoundariesSummary;
  extras: ExtrasSummary;
}

export interface AnalyticsUpdateWsEvent {
  type: "analytics_update";
  match_id: number;
  innings: number;
  summary: AnalyticsUpdateSummary;
  win_probability: WinProbabilityResponse;
}

export interface LeaderboardUpdateWsEvent {
  type: "leaderboard_update";
  match_id: number;
  innings: number;
  over: number;
  leaderboard: LeaderboardEntry[];
}

export interface CommentaryWsEvent {
  type: "commentary";
  commentary: CommentaryItem;
}

export interface ChatMessageWsEvent {
  type: "chat_message";
  message: ChatMessageItem;
}

export interface InningsSummaryItem {
  id: number;
  match_id: number;
  innings: number;
  highlights: string[];
  source_provider: "gemini" | "fallback" | string;
  status: string;
  created_at: string | null;
}

export interface InningsSummaryWsEvent {
  type: "innings_summary";
  summary: InningsSummaryItem;
}

export type MatchWsEvent =
  | BallEventPayload
  | CommentaryWsEvent
  | ChatMessageWsEvent
  | LeaderboardUpdateWsEvent
  | AnalyticsUpdateWsEvent
  | InningsSummaryWsEvent;

export interface SimulateResponse {
  status: string;
  match_id: number;
  public_id: string;
  slug?: string | null;
  [key: string]: unknown;
}

export type ConnectionState = "CONNECTING" | "LIVE" | "RECONNECTING" | "DISCONNECTED";

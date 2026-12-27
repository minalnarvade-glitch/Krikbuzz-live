/**
 * Strict TypeScript types matching backend/schemas/live_matches.py (CricketData API).
 */

export type LiveStatusFilter = "all" | "live" | "upcoming" | "completed";

export interface LiveTeamInfo {
  name?: string;
  shortname?: string;
  img?: string;
}

export interface LiveScoreInning {
  r?: number;
  w?: number;
  o?: number;
  inning?: string;
}

export interface LiveMatchCapabilities {
  scorecard_supported: boolean;
  ball_by_ball: boolean;
  predictions: boolean;
  ai_ball_commentary: boolean;
  over_by_over_analytics: boolean;
}

export interface LiveMatchItem {
  source: "real";
  provider: string;
  external_id: string;
  series_id: string | null;
  name: string;
  match_type: string | null;
  status_text: string | null;
  normalized_status: "live" | "upcoming" | "completed" | string;
  venue: string | null;
  start_time_gmt: string | null;
  teams: string[];
  team_info: LiveTeamInfo[];
  score: LiveScoreInning[];
  toss_winner: string | null;
  toss_choice: string | null;
  match_winner: string | null;
  fantasy_enabled: boolean;
  bbb_enabled: boolean;
  has_squad: boolean;
  has_scorecard: boolean;
  match_started: boolean;
  match_ended: boolean;
  last_synced_at: string | null;
}

export interface LiveMatchesListResponse {
  source: "real";
  matches: LiveMatchItem[];
  total: number;
  offset: number;
  limit: number;
  status_filter: string;
  stale: boolean;
  quota_exhausted: boolean;
  provider_status: string;
  provider_enabled?: boolean;
  last_successful_refresh?: string | null;
  retry_after_seconds?: number | null;
  message: string | null;
}

export interface LiveMatchDetailResponse {
  source: "real";
  match: LiveMatchItem;
  stale: boolean;
  quota_exhausted: boolean;
  provider_status?: string;
  provider_enabled?: boolean;
  from_cache?: boolean;
  retry_after_seconds?: number | null;
  capabilities: LiveMatchCapabilities;
  message: string | null;
}

export interface ProviderBattingRow {
  batsman?: { id?: string; name?: string };
  dismissal?: string;
  "dismissal-text"?: string;
  "dismissal-info"?: string;
  r?: number | null;
  b?: number | null;
  "4s"?: number | null;
  "6s"?: number | null;
  sr?: number | null;
}

export interface ProviderBowlingRow {
  bowler?: { id?: string; name?: string };
  o?: number | null;
  m?: number | null;
  r?: number | null;
  w?: number | null;
  nb?: number | null;
  wd?: number | null;
  eco?: number | null;
}

export interface ProviderFallOfWicket {
  wicket?: number | string;
  wicket_number?: number | string;
  score?: number | string;
  runs?: number | string;
  batter?: string;
  batsman?: string | { name?: string };
  over?: number | string;
  overs?: number | string;
}

export interface ProviderScorecardInning {
  inning?: string;
  batting?: ProviderBattingRow[];
  bowling?: ProviderBowlingRow[];
  extras?: {
    byes?: number;
    legbyes?: number;
    wides?: number;
    noballs?: number;
    penalty?: number;
    total?: number;
    b?: number;
    lb?: number;
    w?: number;
    nb?: number;
    p?: number;
  };
  totals?: {
    r?: number;
    w?: number;
    o?: number;
  };
  fow?: ProviderFallOfWicket[];
  fallOfWickets?: ProviderFallOfWicket[];
  fall_of_wickets?: ProviderFallOfWicket[];
}

export interface LiveMatchScorecardResponse {
  source: "real";
  external_id: string;
  available: boolean;
  scorecard: { scorecard?: ProviderScorecardInning[] } | null;
  fetched_at: string | null;
  stale: boolean;
  quota_exhausted: boolean;
  provider_status?: string;
  provider_enabled?: boolean;
  from_cache?: boolean;
  retry_after_seconds?: number | null;
  message: string | null;
}

export interface RealChatMessageItem {
  id: number;
  external_id: string;
  user_name: string;
  name: string;
  text: string;
  created_at: string | null;
}

export interface RealChatHistoryResponse {
  messages: RealChatMessageItem[];
  has_more: boolean;
  next_before: number | null;
}

export interface RealPredictionDistributionItem {
  team: string;
  count: number;
  percentage: number;
}

export interface RealPredictionStateResponse {
  external_id: string;
  provider: string;
  status: "OPEN" | "LOCKED" | "COMPLETED";
  is_open: boolean;
  lock_rule: string;
  lock_reason: string | null;
  teams: string[];
  verified_winner: string | null;
  points_for_correct: number;
  total_predictions: number;
  distribution: RealPredictionDistributionItem[];
  user_prediction: {
    id: number;
    predicted_winner: string;
    status: "pending" | "scored";
    is_correct: boolean | null;
    points_awarded: number | null;
    created_at: string | null;
  } | null;
}

export interface RealLeaderboardEntry {
  rank: number;
  name: string;
  points: number;
  correct: number;
  total_predictions: number;
}

export interface RealLeaderboardResponse {
  source?: string;
  external_id?: string;
  leaderboard: RealLeaderboardEntry[];
  pending_predictions?: number;
}

export interface RealMatchCommentaryEntry {
  id: number;
  provider: string;
  external_id: string;
  snapshot_hash: string;
  score_snapshot_text: string;
  text: string;
  source_provider: "gemini" | "fallback" | string;
  source_label: string;
  source_type: "ai_match_state_commentary" | "match_state_commentary" | string;
  created_at: string | null;
}

export interface RealMatchCommentaryResponse {
  external_id: string;
  provider: string;
  available: boolean;
  ball_by_ball_available: boolean;
  source_type: string;
  label: string;
  provider_used: "gemini" | "fallback" | null;
  unavailable_reason: string | null;
  latest: RealMatchCommentaryEntry | null;
  entries: RealMatchCommentaryEntry[];
  refreshed: boolean;
}

export interface RealVoteOption {
  team: string;
  votes: number;
  percentage: number;
}

export interface RealVoteSummaryResponse {
  external_id: string;
  is_open: boolean;
  total_votes: number;
  user_vote: string | null;
  options: RealVoteOption[];
}

export interface RealHeuristicEstimate {
  available: boolean;
  method: "heuristic";
  is_estimate: boolean;
  kind: string;
  target?: number;
  runs_needed?: number;
  balls_remaining?: number;
  reason: string | null;
  disclaimer: string;
  teams: Array<{ team: string; probability: number }>;
}

export interface RealOverPoint {
  over: number;
  runs: number;
  extras: number | null;
  is_incomplete: boolean;
  cumulative_runs: number;
}

export interface RealInningsOvers {
  index: number;
  inning: string;
  overs: RealOverPoint[];
}

export interface RealMatchAnalyticsResponse {
  external_id: string;
  provider: string;
  normalized_status: string;
  over_by_over_available: boolean;
  ball_by_ball_available: boolean;
  unavailable_reason: string | null;
  innings_summary: Array<{
    index: number;
    inning: string;
    runs: number;
    wickets: number | null;
    overs: number | null;
    run_rate: number | null;
    cumulative_runs: number;
  }>;
  overs_by_inning?: RealInningsOvers[];
  scorecard_available: boolean;
  boundaries: { fours: number; sixes: number; total: number } | null;
  extras_total: number | null;
  top_batters: Array<{
    name: string;
    runs: number;
    balls: number;
    fours: number;
    sixes: number;
    strike_rate: number;
  }>;
  top_bowlers: Array<{
    name: string;
    overs: number | string;
    runs: number;
    wickets: number;
    economy: number;
  }>;
  win_probability: RealHeuristicEstimate;
}

export interface RealMatchSummaryResponse {
  external_id: string;
  provider: string;
  source_type: string;
  ball_by_ball_available: boolean;
  label: string;
  normalized_status: string;
  verified_winner: string | null;
  highlights: string[];
  last_synced_at: string | null;
}

export interface RealAskResponse {
  answer: string;
  sources: { grounded: boolean; source: string };
}

import type { MatchSummary } from "@/types/api";

export function formatMatchStatus(status: string): string {
  switch (status.toLowerCase()) {
    case "live":
      return "LIVE";
    case "completed":
      return "COMPLETED";
    case "abandoned":
      return "ABANDONED";
    case "scheduled":
    default:
      return "UPCOMING";
  }
}

export function formatMatchState(state: string): string {
  switch (state) {
    case "innings_1":
      return "1st Innings";
    case "innings_break":
      return "Innings Break";
    case "innings_2":
      return "2nd Innings";
    case "completed":
      return "Final";
    case "scheduled":
    default:
      return "Scheduled";
  }
}

export function hasScoreData(match: MatchSummary): boolean {
  return match.legal_balls > 0 || match.runs > 0 || match.wickets > 0 || match.status === "live" || match.status === "completed";
}

export function formatScoreLine(match: MatchSummary): string {
  return `${match.runs}/${match.wickets} (${match.current_overs} ov)`;
}

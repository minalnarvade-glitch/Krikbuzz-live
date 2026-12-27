import { apiRequest } from "@/services/apiClient";
import type {
  AskMatchResponse,
  BallEventPayload,
  ChatHistoryResponse,
  ChatMessageItem,
  CommentaryItem,
  InningsSummaryItem,
  LeaderboardEntry,
  MatchAnalyticsResponse,
  MatchDetail,
  PlayerStatsResponse,
  PredictionBucket,
  PredictionStatusResponse,
  PredictionSubmitResponse,
  SimulateResponse,
  WinProbabilityResponse,
} from "@/types/match";

export const matchCentreService = {
  getMatch(matchRef: string, token?: string | null): Promise<MatchDetail> {
    return apiRequest<MatchDetail>(`/api/matches/${encodeURIComponent(matchRef)}`, {
      method: "GET",
      token,
      cache: "no-store",
    });
  },

  getBalls(matchRef: string, since = 0): Promise<{ balls: BallEventPayload[] }> {
    const safeSince = Math.max(0, Math.floor(since));
    return apiRequest<{ balls: BallEventPayload[] }>(
      `/api/matches/${encodeURIComponent(matchRef)}/balls?since=${safeSince}`,
      { method: "GET", cache: "no-store" }
    );
  },

  getPredictionStatus(
    matchRef: string,
    innings: number,
    over: number,
    token?: string | null
  ): Promise<PredictionStatusResponse> {
    const qs = new URLSearchParams({ innings: String(innings), over: String(over) });
    return apiRequest<PredictionStatusResponse>(
      `/api/matches/${encodeURIComponent(matchRef)}/predictions/status?${qs.toString()}`,
      { method: "GET", token, cache: "no-store" }
    );
  },

  submitPrediction(
    matchRef: string,
    payload: { innings: number; over: number; bucket: PredictionBucket },
    token: string
  ): Promise<PredictionSubmitResponse> {
    return apiRequest<PredictionSubmitResponse>(
      `/api/matches/${encodeURIComponent(matchRef)}/predictions`,
      { method: "POST", body: payload, token }
    );
  },

  getLeaderboard(matchRef: string): Promise<{ leaderboard: LeaderboardEntry[] }> {
    return apiRequest<{ leaderboard: LeaderboardEntry[] }>(
      `/api/matches/${encodeURIComponent(matchRef)}/leaderboard`,
      { method: "GET", cache: "no-store" }
    );
  },

  getChatHistory(
    matchRef: string,
    options: { limit?: number; before?: number | null } = {}
  ): Promise<ChatHistoryResponse> {
    const qs = new URLSearchParams();
    if (options.limit) qs.set("limit", String(options.limit));
    if (options.before) qs.set("before", String(options.before));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<ChatHistoryResponse>(
      `/api/matches/${encodeURIComponent(matchRef)}/chat${suffix}`,
      { method: "GET", cache: "no-store" }
    );
  },

  postChatMessage(matchRef: string, text: string, token: string): Promise<ChatMessageItem> {
    return apiRequest<ChatMessageItem>(`/api/matches/${encodeURIComponent(matchRef)}/chat`, {
      method: "POST",
      body: { text },
      token,
    });
  },

  getCommentary(
    matchRef: string,
    options: { innings?: number; since?: number; limit?: number } = {}
  ): Promise<{ commentary: CommentaryItem[] }> {
    const qs = new URLSearchParams();
    if (options.innings) qs.set("innings", String(options.innings));
    if (typeof options.since === "number") qs.set("since", String(Math.max(0, options.since)));
    if (options.limit) qs.set("limit", String(options.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<{ commentary: CommentaryItem[] }>(
      `/api/matches/${encodeURIComponent(matchRef)}/commentary${suffix}`,
      { method: "GET", cache: "no-store" }
    );
  },

  getInningsSummaries(
    matchRef: string,
    innings?: number
  ): Promise<{ summaries: InningsSummaryItem[] }> {
    const suffix = innings ? `?innings=${innings}` : "";
    return apiRequest<{ summaries: InningsSummaryItem[] }>(
      `/api/matches/${encodeURIComponent(matchRef)}/innings-summary${suffix}`,
      { method: "GET", cache: "no-store" }
    );
  },

  askMatch(matchRef: string, question: string, token: string): Promise<AskMatchResponse> {
    return apiRequest<AskMatchResponse>(`/api/matches/${encodeURIComponent(matchRef)}/ask`, {
      method: "POST",
      body: { question },
      token,
    });
  },

  getPlayerStats(matchRef: string, innings?: number): Promise<PlayerStatsResponse> {
    const suffix = innings ? `?innings=${innings}` : "";
    return apiRequest<PlayerStatsResponse>(
      `/api/matches/${encodeURIComponent(matchRef)}/players/stats${suffix}`,
      { method: "GET", cache: "no-store" }
    );
  },

  getAnalytics(matchRef: string): Promise<MatchAnalyticsResponse> {
    return apiRequest<MatchAnalyticsResponse>(
      `/api/matches/${encodeURIComponent(matchRef)}/analytics`,
      { method: "GET", cache: "no-store" }
    );
  },

  getWinProbability(matchRef: string): Promise<WinProbabilityResponse> {
    return apiRequest<WinProbabilityResponse>(
      `/api/matches/${encodeURIComponent(matchRef)}/win-probability`,
      { method: "GET", cache: "no-store" }
    );
  },

  startSimulator(matchRef: string, token: string): Promise<SimulateResponse> {
    return apiRequest<SimulateResponse>(
      `/api/matches/${encodeURIComponent(matchRef)}/simulate`,
      { method: "POST", token }
    );
  },
};

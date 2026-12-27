import { apiRequest } from "@/services/apiClient";
import type {
  LiveMatchDetailResponse,
  LiveMatchesListResponse,
  LiveMatchScorecardResponse,
  LiveStatusFilter,
  RealAskResponse,
  RealChatHistoryResponse,
  RealChatMessageItem,
  RealLeaderboardResponse,
  RealMatchAnalyticsResponse,
  RealMatchCommentaryResponse,
  RealMatchSummaryResponse,
  RealPredictionStateResponse,
  RealVoteSummaryResponse,
} from "@/types/live";

export const liveMatchesService = {
  list(params: { status?: LiveStatusFilter; offset?: number; limit?: number } = {}): Promise<LiveMatchesListResponse> {
    const qs = new URLSearchParams();
    qs.set("status", params.status ?? "all");
    if (typeof params.offset === "number") qs.set("offset", String(Math.max(0, params.offset)));
    if (typeof params.limit === "number") qs.set("limit", String(params.limit));
    return apiRequest<LiveMatchesListResponse>(`/api/live/matches?${qs.toString()}`, {
      method: "GET",
      cache: "no-store",
    });
  },

  getDetail(externalId: string): Promise<LiveMatchDetailResponse> {
    return apiRequest<LiveMatchDetailResponse>(
      `/api/live/matches/${encodeURIComponent(externalId)}`,
      { method: "GET", cache: "no-store" }
    );
  },

  getScorecard(externalId: string): Promise<LiveMatchScorecardResponse> {
    return apiRequest<LiveMatchScorecardResponse>(
      `/api/live/matches/${encodeURIComponent(externalId)}/scorecard`,
      { method: "GET", cache: "no-store" }
    );
  },

  getChat(externalId: string, opts: { limit?: number; before?: number | null } = {}): Promise<RealChatHistoryResponse> {
    const qs = new URLSearchParams();
    if (opts.limit) qs.set("limit", String(opts.limit));
    if (opts.before) qs.set("before", String(opts.before));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<RealChatHistoryResponse>(
      `/api/live/matches/${encodeURIComponent(externalId)}/chat${suffix}`,
      { method: "GET", cache: "no-store" }
    );
  },

  postChat(externalId: string, text: string, token: string): Promise<RealChatMessageItem> {
    return apiRequest<RealChatMessageItem>(
      `/api/live/matches/${encodeURIComponent(externalId)}/chat`,
      { method: "POST", body: { text }, token }
    );
  },

  getPredictions(externalId: string, token?: string | null): Promise<RealPredictionStateResponse> {
    return apiRequest<RealPredictionStateResponse>(
      `/api/live/matches/${encodeURIComponent(externalId)}/predictions`,
      { method: "GET", token, cache: "no-store" }
    );
  },

  submitPrediction(externalId: string, predictedWinner: string, token: string): Promise<unknown> {
    return apiRequest(`/api/live/matches/${encodeURIComponent(externalId)}/predictions`, {
      method: "POST",
      body: { predicted_winner: predictedWinner },
      token,
    });
  },

  getMatchLeaderboard(externalId: string): Promise<RealLeaderboardResponse> {
    return apiRequest<RealLeaderboardResponse>(
      `/api/live/matches/${encodeURIComponent(externalId)}/leaderboard`,
      { method: "GET", cache: "no-store" }
    );
  },

  getOverallLeaderboard(): Promise<RealLeaderboardResponse> {
    return apiRequest<RealLeaderboardResponse>(
      `/api/live/leaderboard`,
      { method: "GET", cache: "no-store" }
    );
  },

  getCommentary(externalId: string, limit = 20): Promise<RealMatchCommentaryResponse> {
    return apiRequest<RealMatchCommentaryResponse>(
      `/api/live/matches/${encodeURIComponent(externalId)}/commentary?limit=${limit}`,
      { method: "GET", cache: "no-store" }
    );
  },

  getVotes(externalId: string, token?: string | null): Promise<RealVoteSummaryResponse> {
    return apiRequest<RealVoteSummaryResponse>(
      `/api/live/matches/${encodeURIComponent(externalId)}/votes`,
      { method: "GET", token, cache: "no-store" }
    );
  },

  castVote(externalId: string, teamChoice: string, token: string): Promise<RealVoteSummaryResponse> {
    return apiRequest<RealVoteSummaryResponse>(
      `/api/live/matches/${encodeURIComponent(externalId)}/votes`,
      { method: "POST", body: { team_choice: teamChoice }, token }
    );
  },

  getAnalytics(externalId: string): Promise<RealMatchAnalyticsResponse> {
    return apiRequest<RealMatchAnalyticsResponse>(
      `/api/live/matches/${encodeURIComponent(externalId)}/analytics`,
      { method: "GET", cache: "no-store" }
    );
  },

  getSummary(externalId: string): Promise<RealMatchSummaryResponse> {
    return apiRequest<RealMatchSummaryResponse>(
      `/api/live/matches/${encodeURIComponent(externalId)}/summary`,
      { method: "GET", cache: "no-store" }
    );
  },

  askMatch(externalId: string, question: string, token: string): Promise<RealAskResponse> {
    return apiRequest<RealAskResponse>(
      `/api/live/matches/${encodeURIComponent(externalId)}/ask`,
      { method: "POST", body: { question }, token }
    );
  },
};

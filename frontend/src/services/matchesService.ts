import { apiRequest } from "@/services/apiClient";
import type { MatchSummary } from "@/types/api";

export interface ListMatchesParams {
  status?: string;
  limit?: number;
  token?: string | null;
}

export const matchesService = {
  list(params: ListMatchesParams = {}): Promise<MatchSummary[]> {
    const qs = new URLSearchParams();
    if (params.status) {
      qs.set("status", params.status);
    }
    if (typeof params.limit === "number") {
      qs.set("limit", String(params.limit));
    }
    const query = qs.toString();
    return apiRequest<MatchSummary[]>(`/api/matches${query ? `?${query}` : ""}`, {
      method: "GET",
      token: params.token ?? undefined,
      cache: "no-store",
    });
  },
};

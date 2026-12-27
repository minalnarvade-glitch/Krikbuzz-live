"use client";

import { useCallback, useEffect, useState } from "react";

import { ApiError } from "@/services/apiClient";
import { matchesService } from "@/services/matchesService";
import { useAuthStore } from "@/store/authStore";
import type { MatchSummary } from "@/types/api";

interface UseMatchesResult {
  matches: MatchSummary[];
  isLoading: boolean;
  error: string | null;
  refetch: () => Promise<void>;
}

export function useMatches(enabled = true): UseMatchesResult {
  const token = useAuthStore((s) => s.token);
  const [matches, setMatches] = useState<MatchSummary[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(enabled);
  const [error, setError] = useState<string | null>(null);

  const fetchMatches = useCallback(async () => {
    if (!enabled) {
      return;
    }
    setIsLoading(true);
    setError(null);
    try {
      const data = await matchesService.list({ token });
      setMatches(Array.isArray(data) ? data : []);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Failed to load matches. Please try again.");
      }
    } finally {
      setIsLoading(false);
    }
  }, [enabled, token]);

  useEffect(() => {
    if (!enabled) {
      return;
    }
    let active = true;
    queueMicrotask(() => {
      if (active) {
        void fetchMatches();
      }
    });
    return () => {
      active = false;
    };
  }, [enabled, fetchMatches]);

  return { matches, isLoading, error, refetch: fetchMatches };
}

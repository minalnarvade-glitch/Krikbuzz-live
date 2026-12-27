"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AlertTriangle, FlaskConical, RefreshCw, ShieldCheck } from "lucide-react";

import { MatchCard } from "@/components/matches/MatchCard";
import { RealMatchCard } from "@/components/matches/RealMatchCard";
import { Button } from "@/components/ui/Button";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/States";
import { useMatches } from "@/hooks/useMatches";
import { cn } from "@/lib/cn";
import { sortRealMatches } from "@/lib/cricketFormat";
import { ApiError } from "@/services/apiClient";
import { liveMatchesService } from "@/services/liveMatchesService";
import { useAuthStore } from "@/store/authStore";
import type { LiveMatchItem, LiveStatusFilter } from "@/types/live";

type MatchesMode = "real" | "demo";

const STATUS_TABS: Array<{ id: LiveStatusFilter; label: string }> = [
  { id: "all", label: "All" },
  { id: "live", label: "LIVE" },
  { id: "upcoming", label: "UPCOMING" },
  { id: "completed", label: "COMPLETED" },
];

const PAGE_SIZE = 50;
const REAL_POLL_INTERVAL_MS = 60_000;

function emptyStateCopy(filter: LiveStatusFilter): { title: string; message: string } {
  switch (filter) {
    case "live":
      return {
        title: "No live real matches right now",
        message:
          "There are currently no real matches in progress from CricketData. Check Upcoming or Completed fixtures, or open Demo Mode to explore the simulated match separately.",
      };
    case "upcoming":
      return {
        title: "No upcoming real matches found",
        message:
          "No upcoming fixtures are listed in the current CricketData feed. We never substitute simulated matches into Real Matches.",
      };
    case "completed":
      return {
        title: "No completed real matches found",
        message:
          "No completed fixtures are cached yet for this filter. We never substitute simulated matches into Real Matches.",
      };
    default:
      return {
        title: "No real matches found",
        message:
          "No real cricket fixtures are available right now. We never display simulated matches as real fixtures.",
      };
  }
}

export function MatchesView() {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const user = useAuthStore((s) => s.user);

  const [mode, setMode] = useState<MatchesMode>("real");
  const [statusFilter, setStatusFilter] = useState<LiveStatusFilter>("all");

  const [realMatches, setRealMatches] = useState<LiveMatchItem[]>([]);
  const [realTotal, setRealTotal] = useState(0);
  const [realLoading, setRealLoading] = useState(true);
  const [realLoadingMore, setRealLoadingMore] = useState(false);
  const [realError, setRealError] = useState<string | null>(null);
  const [realNotice, setRealNotice] = useState<string | null>(null);
  const [isStale, setIsStale] = useState(false);
  const [providerStatus, setProviderStatus] = useState<string>("ok");
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null);

  const inFlightRef = useRef(false);
  const pollPausedRef = useRef(false);
  const pollCooldownUntilRef = useRef<number>(0);
  const realMatchesRef = useRef<LiveMatchItem[]>([]);

  useEffect(() => {
    realMatchesRef.current = realMatches;
  }, [realMatches]);

  const {
    matches: demoMatches,
    isLoading: demoLoading,
    error: demoError,
    refetch: refetchDemo,
  } = useMatches(isAuthenticated && mode === "demo");

  const fetchRealMatches = useCallback(
    async (opts: { background?: boolean; append?: boolean; targetOffset?: number } = {}) => {
      if (opts.background && inFlightRef.current) return;
      inFlightRef.current = true;
      const currentList = realMatchesRef.current;
      const nextOffset = opts.targetOffset ?? (opts.append ? currentList.length : 0);
      if (opts.append) {
        setRealLoadingMore(true);
      } else if (!opts.background) {
        setRealLoading(true);
      }
      if (!opts.background) {
        setRealError(null);
      }
      try {
        const res = await liveMatchesService.list({
          status: statusFilter,
          offset: opts.background ? 0 : nextOffset,
          limit: PAGE_SIZE,
        });
        const incoming = res.matches ?? [];
        if (opts.append || (opts.background && currentList.length > PAGE_SIZE)) {
          setRealMatches((prev) => {
            const byId = new Map<string, LiveMatchItem>();
            for (const m of prev) byId.set(m.external_id, m);
            for (const m of incoming) byId.set(m.external_id, m);
            return sortRealMatches(Array.from(byId.values()));
          });
        } else if (incoming.length > 0 || !opts.background || currentList.length === 0) {
          setRealMatches(sortRealMatches(incoming));
        }
        setRealTotal(typeof res.total === "number" ? res.total : incoming.length);
        const statusCode = res.provider_status ?? "ok";
        setProviderStatus(statusCode);
        setIsStale(Boolean(res.stale) || res.provider_enabled === false || statusCode === "provider_timeout");
        if (res.last_successful_refresh) {
          setLastUpdatedAt(res.last_successful_refresh);
        }
        // Protect API quota: pause polling when disabled, exhausted, or in timeout cooldown
        if (res.provider_enabled === false || statusCode === "provider_disabled" || res.quota_exhausted || statusCode === "quota_exhausted") {
          pollPausedRef.current = true;
          pollCooldownUntilRef.current = 0;
        } else if (typeof res.retry_after_seconds === "number" && res.retry_after_seconds > 0) {
          pollPausedRef.current = false;
          pollCooldownUntilRef.current = Date.now() + res.retry_after_seconds * 1000;
        } else if (statusCode === "provider_timeout" || statusCode === "provider_unreachable" || statusCode === "provider_outage") {
          pollPausedRef.current = false;
          pollCooldownUntilRef.current = Date.now() + 30_000;
        } else {
          pollPausedRef.current = false;
          pollCooldownUntilRef.current = 0;
        }

        setRealNotice(
          res.message ??
            (statusCode === "provider_timeout"
              ? "CricketData provider timed out — showing cached data."
              : res.quota_exhausted
              ? "Daily soft limit reached — showing cached data."
              : res.stale
              ? "Showing cached data."
              : null)
        );
      } catch (err) {
        const msg =
          err instanceof ApiError
            ? err.message
            : "Unable to load real cricket matches from the provider.";
        const timedOut = err instanceof ApiError && err.status === 504;
        if (timedOut) {
          setProviderStatus("provider_timeout");
          pollCooldownUntilRef.current = Date.now() + 30_000;
        }
        // Preserve already-loaded cached data on background refresh / load-more / timeout failures
        if ((!opts.background && !opts.append) || currentList.length === 0) {
          if (currentList.length > 0 && timedOut) {
            setIsStale(true);
            setRealNotice(`CricketData provider timed out — showing cached data. (${msg})`);
          } else {
            setRealError(msg);
          }
        } else {
          setIsStale(true);
          setRealNotice(`Refresh failed — showing cached data. (${msg})`);
        }
      } finally {
        inFlightRef.current = false;
        if (opts.append) {
          setRealLoadingMore(false);
        } else if (!opts.background) {
          setRealLoading(false);
        }
      }
    },
    [statusFilter]
  );

  const handleLoadAllCached = useCallback(async () => {
    if (realLoadingMore || realMatches.length >= realTotal) return;
    setRealLoadingMore(true);
    setRealError(null);
    try {
      const byId = new Map<string, LiveMatchItem>();
      for (const m of realMatches) byId.set(m.external_id, m);
      let cursor = realMatches.length;
      while (cursor < realTotal) {
        const res = await liveMatchesService.list({
          status: statusFilter,
          offset: cursor,
          limit: PAGE_SIZE,
        });
        const pageItems = res.matches ?? [];
        if (pageItems.length === 0) break;
        for (const m of pageItems) byId.set(m.external_id, m);
        cursor += pageItems.length;
      }
      setRealMatches(sortRealMatches(Array.from(byId.values())));
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Failed to load remaining cached matches.";
      setRealNotice(msg);
      setIsStale(true);
    } finally {
      setRealLoadingMore(false);
    }
  }, [realLoadingMore, realMatches, realTotal, statusFilter]);

  // Initial & filter-change load via microtask to satisfy strict React Hooks ESLint rules
  useEffect(() => {
    if (mode !== "real") return;
    let active = true;
    queueMicrotask(() => {
      if (active) {
        void fetchRealMatches({ targetOffset: 0 });
      }
    });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, statusFilter]);

  // Respectful periodic refresh paused when tab is hidden, provider disabled, exhausted, or cooling down
  useEffect(() => {
    if (mode !== "real") return;
    const id = window.setInterval(() => {
      if (document.visibilityState !== "visible") return;
      if (pollPausedRef.current) return;
      if (Date.now() < pollCooldownUntilRef.current) return;
      if (inFlightRef.current) return;
      void fetchRealMatches({ background: true });
    }, REAL_POLL_INTERVAL_MS);
    return () => window.clearInterval(id);
  }, [mode, fetchRealMatches]);

  const handleRefresh = () => {
    if (mode === "real") {
      void fetchRealMatches();
    } else {
      void refetchDemo();
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div className="space-y-1">
          <h1 className="font-display text-3xl font-extrabold tracking-tight text-white">
            Matches
          </h1>
          <p className="text-sm text-slate-400">
            {user ? `Signed in as ${user.name}. ` : ""}
            {mode === "real"
              ? "Real cricket fixtures from CricketData API (cached on backend)."
              : "Simulated demo match powered by the Krikbuzz Live simulator."}
          </p>
        </div>

        <Button
          variant="secondary"
          size="sm"
          onClick={handleRefresh}
          disabled={mode === "real" ? realLoading : demoLoading}
          className="self-start sm:self-auto"
        >
          <RefreshCw
            className={`h-4 w-4 ${(mode === "real" ? realLoading : demoLoading) ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          Refresh
        </Button>
      </div>

      {/* Mode Switcher: REAL vs DEMO (strictly separated) */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          role="tablist"
          aria-label="Match source mode"
          className="inline-flex rounded-xl border border-navy-700 bg-navy-900 p-1"
        >
          <button
            type="button"
            role="tab"
            aria-selected={mode === "real"}
            onClick={() => setMode("real")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-bold transition-colors",
              mode === "real"
                ? "bg-pitch-500 text-navy-950"
                : "text-slate-300 hover:bg-navy-800 hover:text-white"
            )}
          >
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
            Real Matches
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "demo"}
            onClick={() => setMode("demo")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-bold transition-colors",
              mode === "demo"
                ? "bg-amber-500 text-navy-950"
                : "text-slate-300 hover:bg-navy-800 hover:text-white"
            )}
          >
            <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
            Demo Mode
          </button>
        </div>

        {mode === "real" && (
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter real matches by status">
            {STATUS_TABS.map((tab) => {
              const active = statusFilter === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setStatusFilter(tab.id)}
                  className={cn(
                    "rounded-full border px-3 py-1 text-xs font-semibold transition-colors",
                    active
                      ? "border-pitch-400 bg-pitch-500/20 text-pitch-300"
                      : "border-navy-600 bg-navy-900 text-slate-300 hover:border-slate-500 hover:text-white"
                  )}
                >
                  {tab.label}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {mode === "real" ? (
        <div className="space-y-4">
          {(isStale || realNotice) && realMatches.length > 0 && (
            <div
              role="status"
              data-testid="real-matches-status-banner"
              className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/40 bg-amber-950/25 px-3.5 py-2.5 text-xs text-amber-200"
            >
              <span className="flex items-start gap-2">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" aria-hidden="true" />
                <span>
                  <strong className="mr-1.5 uppercase tracking-wider text-amber-300">
                    {providerStatus === "provider_timeout"
                      ? "Provider timeout"
                      : providerStatus === "provider_disabled"
                      ? "Refresh disabled"
                      : providerStatus === "quota_exhausted"
                      ? "Quota limit"
                      : "Stale cache"}
                    :
                  </strong>
                  {realNotice ?? "Showing cached data."}
                  {lastUpdatedAt && (
                    <span className="ml-1.5 text-amber-300/80">
                      (Last updated: {new Date(lastUpdatedAt).toLocaleString()})
                    </span>
                  )}
                </span>
              </span>
              <Link
                href="/matches/demo"
                className="shrink-0 font-bold text-amber-300 underline decoration-amber-400/60 underline-offset-2 hover:text-white"
              >
                Explore Live Demo (SIMULATED) →
              </Link>
            </div>
          )}

          {realLoading ? (
            <LoadingState message="Loading real cricket matches..." />
          ) : realError ? (
            <ErrorState
              title="Real match feed unavailable"
              message={realError}
              onRetry={() => void fetchRealMatches()}
              retryLabel="Retry"
            />
          ) : realMatches.length === 0 ? (
            (() => {
              const empty = emptyStateCopy(statusFilter);
              return (
                <EmptyState
                  title={empty.title}
                  message={empty.message}
                  action={
                    <div className="flex flex-wrap justify-center gap-2">
                      {statusFilter !== "all" && (
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => setStatusFilter("all")}
                        >
                          View all real matches
                        </Button>
                      )}
                      <Button variant="secondary" size="sm" onClick={() => void fetchRealMatches()}>
                        <RefreshCw className="h-4 w-4" aria-hidden="true" />
                        Check again
                      </Button>
                      <Button variant="primary" size="sm" onClick={() => setMode("demo")}>
                        <FlaskConical className="h-4 w-4" aria-hidden="true" />
                        Open Demo Mode
                      </Button>
                    </div>
                  }
                />
              );
            })()
          ) : (
            <div className="space-y-4">
              <div className="grid grid-cols-1 gap-5 md:grid-cols-2" data-testid="real-matches-grid">
                {realMatches.map((match) => (
                  <RealMatchCard key={match.external_id} match={match} />
                ))}
              </div>
              {realTotal > PAGE_SIZE && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-navy-700 bg-navy-900/70 px-4 py-2.5 text-xs text-slate-300">
                  <span data-testid="real-matches-count">
                    Showing {realMatches.length} of {realTotal} real matches
                    {realMatches.length >= realTotal ? " (all loaded)" : ""}
                  </span>
                  {realMatches.length < realTotal && (
                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={realLoadingMore}
                        isLoading={realLoadingMore}
                        onClick={() =>
                          void fetchRealMatches({ append: true, targetOffset: realMatches.length })
                        }
                      >
                        Load more ({Math.min(PAGE_SIZE, realTotal - realMatches.length)})
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={realLoadingMore}
                        onClick={() => void handleLoadAllCached()}
                      >
                        Show all ({realTotal})
                      </Button>
                    </div>
                  )}
                </div>
              )}
              {realTotal > 0 && realTotal <= PAGE_SIZE && (
                <p className="text-center text-xs text-slate-400" data-testid="real-matches-count">
                  Showing all {realMatches.length} of {realTotal} real matches
                </p>
              )}
            </div>
          )}
        </div>
      ) : demoLoading ? (
        <LoadingState message="Loading simulated demo matches..." />
      ) : demoError ? (
        <ErrorState
          title="Could not load demo matches"
          message={demoError}
          onRetry={() => void refetchDemo()}
        />
      ) : demoMatches.length === 0 ? (
        <EmptyState
          title="No simulated demo matches available"
          message="There are currently no demo matches returned by the server."
          action={
            <Button variant="secondary" size="sm" onClick={() => void refetchDemo()}>
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              Check again
            </Button>
          }
        />
      ) : (
        <div className="space-y-4">
          <div className="rounded-xl border border-amber-500/35 bg-amber-950/20 px-3.5 py-2.5 text-xs text-amber-200">
            <strong>Demo Mode:</strong> Matches below are <strong>SIMULATED</strong> for showcasing
            real-time WebSocket replay, predictions, leaderboard, chat, AI commentary, and analytics.
          </div>
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2" data-testid="demo-matches-grid">
            {demoMatches.map((match) => (
              <MatchCard key={match.id} match={match} />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

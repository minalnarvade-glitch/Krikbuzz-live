"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowLeft, Calendar, Info, MapPin, Radio, RefreshCw } from "lucide-react";

import {
  RealAnalyticsPanel,
  RealChatPanel,
  RealCommentaryPanel,
  RealInsightsPanel,
  RealLeaderboardPanel,
  RealPredictionsPanel,
  RealSummaryAskPanel,
} from "@/components/match/real/RealMatchPanels";
import { saveScorecardSnapshot } from "@/components/pwa/PwaStatusBar";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/States";
import { useRealMatchWebSocket } from "@/hooks/useRealMatchWebSocket";
import { cn } from "@/lib/cn";
import {
  formatMatchScores,
  formatMatchType,
  formatScheduledDate,
  formatScorecardInningLabels,
  formatScoreValues,
  resolveDisplayStatus,
} from "@/lib/cricketFormat";
import { ApiError } from "@/services/apiClient";
import { liveMatchesService } from "@/services/liveMatchesService";
import { useAuthStore } from "@/store/authStore";
import type {
  LiveMatchCapabilities,
  LiveMatchItem,
  LiveMatchScorecardResponse,
  RealChatMessageItem,
  RealLeaderboardEntry,
  RealMatchAnalyticsResponse,
  RealMatchCommentaryEntry,
  RealMatchCommentaryResponse,
  RealMatchSummaryResponse,
  RealPredictionStateResponse,
  RealVoteSummaryResponse,
} from "@/types/live";

type RealTab =
  | "overview"
  | "scorecard"
  | "commentary"
  | "analytics"
  | "insights"
  | "predictions"
  | "leaderboard"
  | "chat"
  | "summary";

const REAL_TABS: Array<{ id: RealTab; label: string }> = [
  { id: "overview", label: "Overview" },
  { id: "scorecard", label: "Scorecard" },
  { id: "commentary", label: "AI Commentary" },
  { id: "analytics", label: "Analytics & Fan Charts" },
  { id: "insights", label: "AI Insights" },
  { id: "predictions", label: "Predictions" },
  { id: "leaderboard", label: "Leaderboard" },
  { id: "chat", label: "Fan Chat" },
  { id: "summary", label: "Summary & Ask" },
];

interface RealMatchViewProps {
  externalId: string;
}

export function RealMatchView({ externalId }: RealMatchViewProps) {
  const token = useAuthStore((s) => s.token);

  const [activeTab, setActiveTab] = useState<RealTab>("overview");
  const [selectedScorecardInning, setSelectedScorecardInning] = useState<number>(0);
  const [match, setMatch] = useState<LiveMatchItem | null>(null);
  const [capabilities, setCapabilities] = useState<LiveMatchCapabilities | null>(null);
  const [scorecardRes, setScorecardRes] = useState<LiveMatchScorecardResponse | null>(null);
  const [analytics, setAnalytics] = useState<RealMatchAnalyticsResponse | null>(null);
  const [summary, setSummary] = useState<RealMatchSummaryResponse | null>(null);
  const [predictionState, setPredictionState] = useState<RealPredictionStateResponse | null>(null);
  const [matchBoard, setMatchBoard] = useState<RealLeaderboardEntry[]>([]);
  const [overallBoard, setOverallBoard] = useState<RealLeaderboardEntry[]>([]);
  const [matchPending, setMatchPending] = useState<number>(0);
  const [overallPending, setOverallPending] = useState<number>(0);
  const [commentary, setCommentary] = useState<RealMatchCommentaryResponse | null>(null);
  const [votes, setVotes] = useState<RealVoteSummaryResponse | null>(null);
  const [chatMessages, setChatMessages] = useState<RealChatMessageItem[]>([]);
  const [wsConnected, setWsConnected] = useState(false);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [staleNotice, setStaleNotice] = useState<string | null>(null);
  const [providerStatus, setProviderStatus] = useState<string>("ok");
  const [isStale, setIsStale] = useState<boolean>(false);
  const [fromCache, setFromCache] = useState<boolean>(true);

  const mergeChatMsg = useCallback((msg: RealChatMessageItem) => {
    setChatMessages((prev) => {
      if (prev.some((m) => m.id === msg.id)) return prev;
      return [...prev, msg].sort((a, b) => a.id - b.id);
    });
  }, []);

  const mergeCommentaryEntry = useCallback((entry: RealMatchCommentaryEntry) => {
    setCommentary((prev) => {
      if (!prev) {
        return {
          external_id: entry.external_id,
          provider: entry.provider,
          available: true,
          ball_by_ball_available: false,
          source_type: entry.source_type,
          label: entry.source_label,
          provider_used: entry.source_provider === "gemini" ? "gemini" : "fallback",
          unavailable_reason: null,
          latest: entry,
          entries: [entry],
          refreshed: true,
        };
      }
      if (prev.entries.some((e) => e.id === entry.id || e.snapshot_hash === entry.snapshot_hash)) {
        return prev;
      }
      const nextEntries = [entry, ...prev.entries].slice(0, 20);
      return {
        ...prev,
        available: true,
        source_type: entry.source_type,
        label: entry.source_label,
        provider_used: entry.source_provider === "gemini" ? "gemini" : "fallback",
        unavailable_reason: null,
        latest: entry,
        entries: nextEntries,
      };
    });
  }, []);

  const refreshCommentary = useCallback(async () => {
    try {
      const cm = await liveMatchesService.getCommentary(externalId);
      if (cm && cm.external_id === externalId) setCommentary(cm);
    } catch {
      // keep existing state
    }
  }, [externalId]);

  const refreshPredictionsAndBoards = useCallback(async () => {
    try {
      const [p, ml, ol] = await Promise.all([
        liveMatchesService.getPredictions(externalId, token).catch(() => null),
        liveMatchesService.getMatchLeaderboard(externalId).catch(() => null),
        liveMatchesService.getOverallLeaderboard().catch(() => null),
      ]);
      if (p) setPredictionState(p);
      if (ml) {
        setMatchBoard(ml.leaderboard);
        setMatchPending(ml.pending_predictions ?? 0);
      }
      if (ol) {
        setOverallBoard(ol.leaderboard);
        setOverallPending(ol.pending_predictions ?? 0);
      }
    } catch {
      // keep existing state
    }
  }, [externalId, token]);

  const load = useCallback(async (opts: { preserveExisting?: boolean } = {}) => {
    const keepCurrent = Boolean(opts.preserveExisting && match && match.external_id === externalId);
    if (!keepCurrent) {
      setLoading(true);
      setMatch(null);
      setScorecardRes(null);
      setCapabilities(null);
      setAnalytics(null);
      setSummary(null);
      setCommentary(null);
      setPredictionState(null);
      setMatchBoard([]);
      setMatchPending(0);
      setVotes(null);
      setChatMessages([]);
      setStaleNotice(null);
      setIsStale(false);
    }
    setError(null);

    try {
      const [det, sc] = await Promise.all([
        liveMatchesService.getDetail(externalId),
        liveMatchesService.getScorecard(externalId).catch(() => null),
      ]);
      setMatch(det.match);
      setCapabilities(det.capabilities);
      setProviderStatus(det.provider_status ?? "ok");
      setIsStale(Boolean(det.stale || det.quota_exhausted));
      setFromCache(det.from_cache !== false);
      // Preserve previously cached scorecard for the SAME match if refresh returns null/error
      if (sc && sc.external_id === externalId) {
        setScorecardRes((prev) =>
          !sc.available && sc.stale && prev && prev.external_id === externalId && prev.available
            ? prev
            : sc
        );
      }
      setStaleNotice(
        det.message ?? (det.stale || det.quota_exhausted ? "Showing cached data." : null)
      );

      // Load real-match interactive centre data (all strictly cached / internal PostgreSQL, zero provider calls)
      const [an, sm, cm, pr, ml, ol, vt, ch] = await Promise.all([
        liveMatchesService.getAnalytics(externalId).catch(() => null),
        liveMatchesService.getSummary(externalId).catch(() => null),
        liveMatchesService.getCommentary(externalId).catch(() => null),
        liveMatchesService.getPredictions(externalId, token).catch(() => null),
        liveMatchesService.getMatchLeaderboard(externalId).catch(() => null),
        liveMatchesService.getOverallLeaderboard().catch(() => null),
        liveMatchesService.getVotes(externalId, token).catch(() => null),
        liveMatchesService.getChat(externalId, { limit: 50 }).catch(() => null),
      ]);
      if (an) setAnalytics(an);
      if (sm) setSummary(sm);
      if (cm && cm.external_id === externalId) setCommentary(cm);
      if (pr) setPredictionState(pr);
      if (ml) {
        setMatchBoard(ml.leaderboard);
        setMatchPending(ml.pending_predictions ?? 0);
      }
      if (ol) {
        setOverallBoard(ol.leaderboard);
        setOverallPending(ol.pending_predictions ?? 0);
      }
      if (vt) setVotes(vt);
      if (ch) setChatMessages(ch.messages);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Failed to load real match details.";
      if (keepCurrent) {
        setIsStale(true);
        setFromCache(true);
        if (err instanceof ApiError && err.status === 504) {
          setProviderStatus("provider_timeout");
        }
        setStaleNotice(`Refresh failed — showing cached data. (${msg})`);
      } else {
        setError(msg);
      }
    } finally {
      setLoading(false);
    }
  }, [externalId, token, match]);

  useEffect(() => {
    let active = true;
    queueMicrotask(() => {
      if (active) void load();
    });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [externalId]);

  // Re-fetch user-scoped predictions & votes when auth token hydrates/changes (without calling CricketData)
  useEffect(() => {
    if (!match) return;
    let active = true;
    void Promise.all([
      liveMatchesService.getPredictions(externalId, token).catch(() => null),
      liveMatchesService.getVotes(externalId, token).catch(() => null),
    ]).then(([pr, vt]) => {
      if (!active) return;
      if (pr) setPredictionState(pr);
      if (vt) setVotes(vt);
    });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  useRealMatchWebSocket({
    externalId,
    provider: match?.provider ?? "cricketdata",
    enabled: Boolean(match),
    onChatMessage: mergeChatMsg,
    onVoteUpdate: setVotes,
    onCommentaryUpdate: mergeCommentaryEntry,
    onStatusChange: setWsConnected,
  });

  // Bonus B: Persist last verified real-match scorecard snapshot for offline PWA display
  useEffect(() => {
    if (!match) return;
    const scoreItems = formatMatchScores(match);
    const scoreSummary =
      scoreItems.length > 0
        ? scoreItems.map((s) => `${s.label}: ${s.scoreText}${s.oversText ? ` (${s.oversText})` : ""}`).join(" • ")
        : "Score unavailable";
    saveScorecardSnapshot({
      key: `live-${match.external_id}`,
      title: match.name,
      scoreText: scoreSummary,
      statusText: match.status_text ?? match.normalized_status,
      savedAt: match.last_synced_at ?? new Date().toISOString(),
      kind: "real",
    });
  }, [match]);

  if (loading) {
    return <LoadingState message="Loading real match centre..." />;
  }

  if (error || !match) {
    return (
      <ErrorState
        title="Could not load real match"
        message={error ?? "Match data is unavailable."}
        onRetry={() => void load()}
      />
    );
  }

  const inningsList = scorecardRes?.available ? scorecardRes.scorecard?.scorecard ?? [] : [];
  const displayStatus = resolveDisplayStatus(match);
  const isLive = displayStatus === "live";
  const isUpcoming = displayStatus === "upcoming";
  const formattedScores = formatMatchScores(match);
  const scorecardLabels = formatScorecardInningLabels(
    inningsList.map((i) => i.inning),
    match
  );
  const matchTypeLabel = formatMatchType(match.match_type);
  const scheduled = formatScheduledDate(match.start_time_gmt);

  return (
    <div className="space-y-5">
      {/* Match Header */}
      <Card className="space-y-4 border-navy-600/80 bg-gradient-to-br from-navy-800/95 to-navy-900 p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/matches"
              className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-slate-300 transition-colors hover:bg-navy-700 hover:text-white"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Matches
            </Link>
            <span
              className={cn(
                "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-bold tracking-wider",
                isLive
                  ? "border-pitch-500/50 bg-pitch-500/15 text-pitch-400"
                  : displayStatus === "completed"
                  ? "border-slate-500/40 bg-slate-500/15 text-slate-300"
                  : "border-sky-500/40 bg-sky-500/15 text-sky-300"
              )}
            >
              {isLive && <Radio className="h-3 w-3 animate-pulse" aria-hidden="true" />}
              {displayStatus.toUpperCase()}
            </span>
            <span className="rounded-full border border-sky-500/40 bg-sky-500/10 px-2 py-0.5 text-[10px] font-bold tracking-wider text-sky-300">
              REAL • CRICKETDATA
            </span>
            <span
              data-testid="real-data-source-badge"
              className={cn(
                "rounded-full border px-2 py-0.5 text-[10px] font-semibold tracking-wider",
                providerStatus === "provider_timeout"
                  ? "border-amber-500/50 bg-amber-500/15 text-amber-300"
                  : providerStatus === "quota_exhausted"
                  ? "border-amber-500/40 bg-amber-500/10 text-amber-200"
                  : "border-navy-600 bg-navy-900/80 text-slate-300"
              )}
            >
              {providerStatus === "provider_disabled"
                ? "CACHED • REFRESH DISABLED"
                : providerStatus === "provider_timeout"
                ? "CACHED • TIMEOUT"
                : providerStatus === "quota_exhausted"
                ? "CACHED • QUOTA LIMIT"
                : isStale
                ? "CACHED • STALE"
                : fromCache
                ? "CACHED"
                : "LIVE SYNC"}
            </span>
          </div>
          <Button variant="secondary" size="sm" onClick={() => void load({ preserveExisting: true })}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </Button>
        </div>

        <div className="min-w-0 space-y-1">
          {(matchTypeLabel || scheduled) && (
            <p className="flex flex-wrap items-center gap-2 text-xs font-semibold uppercase tracking-widest text-slate-400">
              {matchTypeLabel && <span>{matchTypeLabel}</span>}
              {scheduled && (
                <span className="inline-flex items-center gap-1 normal-case tracking-normal">
                  <Calendar className="h-3 w-3" aria-hidden="true" />
                  {scheduled}
                </span>
              )}
            </p>
          )}
          <h1 className="break-words font-display text-2xl font-extrabold text-white sm:text-3xl">
            {match.name}
          </h1>
          {match.venue && (
            <p className="inline-flex items-center gap-1 text-xs text-slate-400">
              <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
              {match.venue}
            </p>
          )}
          {match.status_text && (
            <p className="pt-1 text-sm font-semibold text-pitch-400">{match.status_text}</p>
          )}
          {match.last_synced_at && (
            <p className="text-[11px] text-slate-400" data-testid="real-last-updated">
              Last updated: {new Date(match.last_synced_at).toLocaleString()}
            </p>
          )}
        </div>

        {formattedScores.length > 0 && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {formattedScores.map((inn) => (
              <div
                key={inn.key}
                className="min-w-0 rounded-xl border border-navy-700 bg-navy-950/60 px-4 py-3"
              >
                <p className="truncate text-xs text-slate-400" title={inn.rawLabel ?? inn.label}>
                  {inn.label}
                </p>
                <p className="font-display text-2xl font-black text-pitch-400">{inn.scoreText}</p>
                {inn.oversText && <p className="text-xs text-slate-300">({inn.oversText})</p>}
              </div>
            ))}
            {isLive && formattedScores.length === 1 && match.teams.length >= 2 && (() => {
              const battedLower = formattedScores[0]!.teamLabel.trim().toLowerCase();
              const waitingTeam = match.teams.find((t) => t.trim().toLowerCase() !== battedLower);
              return waitingTeam ? (
                <div className="min-w-0 rounded-xl border border-navy-700/70 bg-navy-950/40 px-4 py-3">
                  <p className="truncate text-xs text-slate-400">{waitingTeam}</p>
                  <p className="font-display text-lg font-bold text-slate-300">Yet to bat</p>
                </div>
              ) : null;
            })()}
          </div>
        )}
      </Card>

      {staleNotice && (
        <div
          role="status"
          className="flex items-start gap-2 rounded-xl border border-amber-500/40 bg-amber-950/25 px-3.5 py-2.5 text-xs text-amber-200"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" aria-hidden="true" />
          <span>{staleNotice}</span>
        </div>
      )}

      {/* Organized 9-tab Real Match Centre navigation (wraps cleanly on mobile) */}
      <div
        role="tablist"
        aria-label="Real Match Centre sections"
        className="flex flex-wrap gap-1.5 rounded-xl border border-navy-700 bg-navy-900/90 p-1.5"
      >
        {REAL_TABS.map((tab) => {
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              data-testid={`real-tab-${tab.id}`}
              onClick={() => setActiveTab(tab.id)}
              className={cn(
                "rounded-lg px-3 py-1.5 text-xs font-semibold",
                active
                  ? "bg-pitch-500 text-navy-950"
                  : "text-slate-300 hover:bg-navy-800 hover:text-white"
              )}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Tab Content */}
      {activeTab === "overview" && (
        <div className="space-y-4">
          <Card className="flex flex-col justify-between gap-3 border-sky-500/35 bg-sky-950/20 text-xs text-sky-100 sm:flex-row sm:items-center">
            <div className="flex items-start gap-3">
              <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" aria-hidden="true" />
              <div className="space-y-1">
                <p className="font-semibold text-white">Real-match coverage notice</p>
                <p className="text-slate-300">
                  Ball-by-ball coverage is{" "}
                  <strong>{capabilities?.ball_by_ball ? "available" : "unavailable"}</strong> on the
                  current provider plan. Match-state AI commentary, winner predictions, real-match
                  fan chat, fan sentiment charts, leaderboards, verified snapshot summaries, and Ask
                  the Match are active for this real match.
                </p>
              </div>
            </div>
            <Link
              href="/matches/demo"
              className="inline-flex shrink-0 items-center justify-center rounded-lg border border-amber-500/45 bg-amber-500/15 px-3.5 py-2 text-xs font-bold text-amber-200 transition-colors hover:border-amber-400 hover:bg-amber-500/25 hover:text-white"
            >
              Open Live Demo (SIMULATED)
            </Link>
          </Card>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <RealPredictionsPanel
              key={`ov-pred-${externalId}`}
              externalId={externalId}
              state={predictionState}
              onUpdated={refreshPredictionsAndBoards}
            />
            <RealChatPanel
              externalId={externalId}
              messages={chatMessages}
              wsConnected={wsConnected}
              onMessageAdded={mergeChatMsg}
            />
          </div>

          {isUpcoming && (
            <RealAnalyticsPanel
              externalId={externalId}
              analytics={analytics}
              votes={votes}
              onVotesChange={setVotes}
            />
          )}
        </div>
      )}

      {activeTab === "scorecard" && (
        inningsList.length === 0 ? (
          <EmptyState
            title="Scorecard unavailable"
            message={
              scorecardRes?.message ??
              "Detailed batting and bowling scorecards are not currently cached or available for this match."
            }
          />
        ) : (
          <div className="space-y-4" data-testid="real-scorecard">
            {inningsList.length > 1 && (
              <div
                className="flex flex-wrap items-center gap-1.5"
                role="group"
                aria-label="Scorecard innings selector"
              >
                <button
                  type="button"
                  onClick={() => setSelectedScorecardInning(0)}
                  className={cn(
                    "rounded-lg border px-2.5 py-1 text-xs font-semibold",
                    selectedScorecardInning === 0
                      ? "border-pitch-400 bg-pitch-500 text-navy-950"
                      : "border-navy-700 bg-navy-900 text-slate-300 hover:border-pitch-500/50"
                  )}
                >
                  All Innings
                </button>
                {inningsList.map((inn, idx) => {
                  const lbl = scorecardLabels[idx] ?? inn.inning ?? `Innings ${idx + 1}`;
                  return (
                    <button
                      key={`sc-sel-${idx}`}
                      type="button"
                      onClick={() => setSelectedScorecardInning(idx + 1)}
                      className={cn(
                        "rounded-lg border px-2.5 py-1 text-xs font-semibold",
                        selectedScorecardInning === idx + 1
                          ? "border-pitch-400 bg-pitch-500 text-navy-950"
                          : "border-navy-700 bg-navy-900 text-slate-300 hover:border-pitch-500/50"
                      )}
                    >
                      {lbl}
                    </button>
                  );
                })}
              </div>
            )}

            {inningsList
              .map((inn, idx) => ({ inn, idx }))
              .filter(({ idx }) => selectedScorecardInning === 0 || selectedScorecardInning === idx + 1)
              .map(({ inn, idx }) => {
                const hasTotals =
                  inn.totals &&
                  (typeof inn.totals.r === "number" ||
                    typeof inn.totals.w === "number" ||
                    typeof inn.totals.o === "number");
                const totals = hasTotals
                  ? formatScoreValues(inn.totals!)
                  : formattedScores[idx]
                  ? {
                      scoreText: formattedScores[idx]!.scoreText,
                      oversText: formattedScores[idx]!.oversText,
                    }
                  : null;
                const scTitle = scorecardLabels[idx] ?? inn.inning ?? `Innings ${idx + 1}`;
                const fowList = inn.fow ?? inn.fallOfWickets ?? inn.fall_of_wickets ?? [];
                const ex = inn.extras;
                const hasExtras =
                  ex &&
                  (typeof ex.total === "number" ||
                    typeof ex.wides === "number" ||
                    typeof ex.w === "number" ||
                    typeof ex.noballs === "number" ||
                    typeof ex.nb === "number" ||
                    typeof ex.byes === "number" ||
                    typeof ex.b === "number" ||
                    typeof ex.legbyes === "number" ||
                    typeof ex.lb === "number");
                return (
                  <Card key={`${inn.inning ?? idx}-${idx}`} className="space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h2
                        className="break-words font-display text-lg font-bold text-white"
                        title={inn.inning ?? scTitle}
                      >
                        {scTitle}
                      </h2>
                      {totals && (
                        <span className="font-display text-sm font-bold text-pitch-400">
                          {totals.scoreText}
                          {totals.oversText ? ` (${totals.oversText})` : ""}
                        </span>
                      )}
                    </div>
                    {(inn.batting?.length ?? 0) > 0 && (
                      <div className="overflow-x-auto">
                        <table className="w-full min-w-[440px] text-left text-xs">
                          <thead>
                            <tr className="border-b border-navy-700 uppercase tracking-wider text-slate-400">
                              <th className="py-2 pr-2">Batter</th>
                              <th className="px-2 py-2 text-right">R</th>
                              <th className="px-2 py-2 text-right">B</th>
                              <th className="px-2 py-2 text-right">4s</th>
                              <th className="px-2 py-2 text-right">6s</th>
                              <th className="py-2 pl-2 text-right">SR</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-navy-700/60">
                            {inn.batting!.map((row, rIdx) => {
                              const dismissal = row["dismissal-text"] ?? row["dismissal-info"] ?? null;
                              return (
                                <tr key={`${row.batsman?.id ?? row.batsman?.name ?? rIdx}`}>
                                  <td className="py-2 pr-2">
                                    <p className="font-medium text-white">{row.batsman?.name ?? "Unknown"}</p>
                                    {dismissal && (
                                      <p className="text-[11px] text-slate-400">{dismissal}</p>
                                    )}
                                  </td>
                                  <td className="px-2 py-2 text-right font-semibold text-white">
                                    {typeof row.r === "number" ? row.r : "N/A"}
                                  </td>
                                  <td className="px-2 py-2 text-right text-slate-300">
                                    {typeof row.b === "number" ? row.b : "N/A"}
                                  </td>
                                  <td className="px-2 py-2 text-right text-slate-300">
                                    {typeof row["4s"] === "number" ? row["4s"] : "N/A"}
                                  </td>
                                  <td className="px-2 py-2 text-right text-slate-300">
                                    {typeof row["6s"] === "number" ? row["6s"] : "N/A"}
                                  </td>
                                  <td className="py-2 pl-2 text-right text-slate-300">
                                    {typeof row.sr === "number" ? row.sr.toFixed(1) : "N/A"}
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}

                    <div className="rounded-lg border border-navy-700/70 bg-navy-900/50 px-3 py-2 text-xs text-slate-300">
                      <span className="font-semibold text-slate-200">Extras: </span>
                      {hasExtras ? (
                        <span>
                          {typeof ex.total === "number" ? ex.total : "N/A"}
                          {` (w ${ex.wides ?? ex.w ?? "N/A"}, nb ${ex.noballs ?? ex.nb ?? "N/A"}, b ${ex.byes ?? ex.b ?? "N/A"}, lb ${ex.legbyes ?? ex.lb ?? "N/A"})`}
                        </span>
                      ) : (
                        <span className="text-slate-400">N/A (not supplied by provider)</span>
                      )}
                    </div>

                    {(inn.bowling?.length ?? 0) > 0 && (
                      <div className="overflow-x-auto">
                        <table className="w-full min-w-[400px] text-left text-xs">
                          <thead>
                            <tr className="border-b border-navy-700 uppercase tracking-wider text-slate-400">
                              <th className="py-2 pr-2">Bowler</th>
                              <th className="px-2 py-2 text-right">O</th>
                              <th className="px-2 py-2 text-right">M</th>
                              <th className="px-2 py-2 text-right">R</th>
                              <th className="px-2 py-2 text-right">W</th>
                              <th className="py-2 pl-2 text-right">Econ</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-navy-700/60">
                            {inn.bowling!.map((row, rIdx) => (
                              <tr key={`${row.bowler?.id ?? row.bowler?.name ?? rIdx}`}>
                                <td className="py-2 pr-2">
                                  <p className="font-medium text-white">{row.bowler?.name ?? "Unknown"}</p>
                                  {(typeof row.wd === "number" || typeof row.nb === "number") && (
                                    <p className="text-[10px] text-slate-400">
                                      wd: {typeof row.wd === "number" ? row.wd : "N/A"} • nb:{" "}
                                      {typeof row.nb === "number" ? row.nb : "N/A"}
                                    </p>
                                  )}
                                </td>
                                <td className="px-2 py-2 text-right text-slate-300">
                                  {typeof row.o === "number" ? row.o : "N/A"}
                                </td>
                                <td className="px-2 py-2 text-right text-slate-300">
                                  {typeof row.m === "number" ? row.m : "N/A"}
                                </td>
                                <td className="px-2 py-2 text-right text-slate-300">
                                  {typeof row.r === "number" ? row.r : "N/A"}
                                </td>
                                <td className="px-2 py-2 text-right font-semibold text-white">
                                  {typeof row.w === "number" ? row.w : "N/A"}
                                </td>
                                <td className="py-2 pl-2 text-right text-slate-300">
                                  {typeof row.eco === "number" ? row.eco.toFixed(2) : "N/A"}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}

                    <div className="space-y-1.5 border-t border-navy-700/70 pt-3" data-testid="real-fow-section">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                        Fall of wickets
                      </h3>
                      {fowList.length === 0 ? (
                        <p className="text-xs text-slate-400">
                          Fall of wickets unavailable from provider for this innings.
                        </p>
                      ) : (
                        <div className="flex flex-wrap gap-2">
                          {fowList.map((f, fIdx) => {
                            const wNum = f.wicket_number ?? f.wicket ?? fIdx + 1;
                            const scVal = f.score ?? f.runs ?? "N/A";
                            const batter =
                              typeof f.batter === "string"
                                ? f.batter
                                : typeof f.batsman === "string"
                                ? f.batsman
                                : f.batsman?.name ?? "N/A";
                            const ov = f.overs ?? f.over ?? "N/A";
                            return (
                              <span
                                key={`rfow-${idx}-${fIdx}`}
                                className="rounded-md border border-navy-700 bg-navy-900/70 px-2.5 py-1 text-xs text-slate-300"
                              >
                                <span className="font-semibold text-red-400">
                                  {wNum}-{scVal}
                                </span>{" "}
                                {batter} ({ov} ov)
                              </span>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  </Card>
                );
              })}
          </div>
        )
      )}

      {activeTab === "commentary" && (
        <RealCommentaryPanel commentary={commentary} onRefresh={refreshCommentary} />
      )}

      {activeTab === "analytics" && (
        <RealAnalyticsPanel
          externalId={externalId}
          analytics={analytics}
          votes={votes}
          onVotesChange={setVotes}
        />
      )}

      {activeTab === "insights" && <RealInsightsPanel analytics={analytics} />}

      {activeTab === "predictions" && (
        <RealPredictionsPanel
          key={`tab-pred-${externalId}`}
          externalId={externalId}
          state={predictionState}
          onUpdated={refreshPredictionsAndBoards}
        />
      )}

      {activeTab === "leaderboard" && (
        <RealLeaderboardPanel
          matchBoard={matchBoard}
          overallBoard={overallBoard}
          matchPending={matchPending}
          overallPending={overallPending}
          onRefresh={refreshPredictionsAndBoards}
        />
      )}

      {activeTab === "chat" && (
        <RealChatPanel
          externalId={externalId}
          messages={chatMessages}
          wsConnected={wsConnected}
          onMessageAdded={mergeChatMsg}
        />
      )}

      {activeTab === "summary" && (
        <RealSummaryAskPanel key={`tab-sum-${externalId}`} externalId={externalId} summary={summary} />
      )}
    </div>
  );
}

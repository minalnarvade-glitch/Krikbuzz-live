"use client";

import { useCallback, useEffect, useState } from "react";

import { AnalyticsPanel } from "@/components/match/AnalyticsPanel";
import { AskMatchPanel } from "@/components/match/AskMatchPanel";
import { BallFeedPanel } from "@/components/match/BallFeedPanel";
import { ChatPanel } from "@/components/match/ChatPanel";
import { CommentaryPanel } from "@/components/match/CommentaryPanel";
import { InningsSummaryCard } from "@/components/match/InningsSummaryCard";
import { MatchHeader } from "@/components/match/MatchHeader";
import { PredictionsPanel } from "@/components/match/PredictionsPanel";
import { ScorecardPanel } from "@/components/match/ScorecardPanel";
import { WinProbabilityCard } from "@/components/match/WinProbabilityCard";
import { saveScorecardSnapshot } from "@/components/pwa/PwaStatusBar";
import { ErrorState, LoadingState } from "@/components/ui/States";
import { useMatchWebSocket } from "@/hooks/useMatchWebSocket";
import { useWicketNotifications } from "@/hooks/useWicketNotifications";
import { cn } from "@/lib/cn";
import { ApiError } from "@/services/apiClient";
import { matchCentreService } from "@/services/matchCentreService";
import { useAuthStore } from "@/store/authStore";
import { useMatchStore } from "@/store/matchStore";

type MobileTab = "live" | "scorecard" | "analytics" | "fans" | "ai";

const TABS: Array<{ id: MobileTab; label: string }> = [
  { id: "live", label: "Live" },
  { id: "scorecard", label: "Score" },
  { id: "analytics", label: "Charts" },
  { id: "fans", label: "Chat" },
  { id: "ai", label: "Ask AI" },
];

interface MatchCentreViewProps {
  matchRef: string;
}

export function MatchCentreView({ matchRef }: MatchCentreViewProps) {
  const token = useAuthStore((s) => s.token);

  const match = useMatchStore((s) => s.match);
  const balls = useMatchStore((s) => s.balls);
  const commentary = useMatchStore((s) => s.commentary);
  const inningsSummaries = useMatchStore((s) => s.inningsSummaries);
  const chatMessages = useMatchStore((s) => s.chatMessages);
  const chatHasMore = useMatchStore((s) => s.chatHasMore);
  const chatNextBefore = useMatchStore((s) => s.chatNextBefore);
  const leaderboard = useMatchStore((s) => s.leaderboard);
  const predictionStatus = useMatchStore((s) => s.predictionStatus);
  const playerStats = useMatchStore((s) => s.playerStats);
  const analytics = useMatchStore((s) => s.analytics);
  const liveAnalyticsSummary = useMatchStore((s) => s.liveAnalyticsSummary);
  const winProbability = useMatchStore((s) => s.winProbability);
  const connectionState = useMatchStore((s) => s.connectionState);

  const resetForMatch = useMatchStore((s) => s.resetForMatch);
  const setMatch = useMatchStore((s) => s.setMatch);
  const mergeBalls = useMatchStore((s) => s.mergeBalls);
  const mergeCommentary = useMatchStore((s) => s.mergeCommentary);
  const mergeInningsSummaries = useMatchStore((s) => s.mergeInningsSummaries);
  const setChatHistory = useMatchStore((s) => s.setChatHistory);
  const setLeaderboard = useMatchStore((s) => s.setLeaderboard);
  const setPredictionStatus = useMatchStore((s) => s.setPredictionStatus);
  const setPlayerStats = useMatchStore((s) => s.setPlayerStats);
  const setAnalytics = useMatchStore((s) => s.setAnalytics);
  const setWinProbability = useMatchStore((s) => s.setWinProbability);

  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [wsReady, setWsReady] = useState(false);
  const [activeTab, setActiveTab] = useState<MobileTab>("live");

  const currentInning = match?.current_inning ?? 1;
  // Once the match is resolved, pin ALL follow-up REST & WS calls to the integer match.id
  // so a rolling `demo` slug rollover can never desync Ask Match, Chat, or Predictions
  // from the scorecard/WebSocket already displayed in this tab.
  const resolvedMatchId = match ? String(match.id) : matchRef;

  // Next open over target: 0-indexed, strictly clamped to [0, match.overs - 1]
  const maxOverIdx = match ? Math.max(0, match.overs - 1) : 0;
  const targetOver = match
    ? match.progress.current_ball > 0
      ? Math.min(maxOverIdx, match.progress.current_over + 1)
      : Math.min(maxOverIdx, match.progress.current_over)
    : 0;

  const refreshPredictionStatus = useCallback(async () => {
    const m = useMatchStore.getState().match;
    if (!m) return;
    const pinnedId = String(m.id);
    const maxIdx = Math.max(0, m.overs - 1);
    const over =
      m.progress.current_ball > 0
        ? Math.min(maxIdx, m.progress.current_over + 1)
        : Math.min(maxIdx, m.progress.current_over);
    try {
      const st = await matchCentreService.getPredictionStatus(pinnedId, m.current_inning, over, token);
      setPredictionStatus(st);
    } catch {
      // keep existing status on transient error
    }
  }, [token, setPredictionStatus]);

  const refreshDerivedData = useCallback(async () => {
    const current = useMatchStore.getState().match;
    const pinnedId = current ? String(current.id) : matchRef;
    try {
      const [detail, stats, an, wp] = await Promise.all([
        matchCentreService.getMatch(pinnedId, token),
        matchCentreService.getPlayerStats(pinnedId),
        matchCentreService.getAnalytics(pinnedId),
        matchCentreService.getWinProbability(pinnedId),
      ]);
      setMatch(detail);
      setPlayerStats(stats);
      setAnalytics(an);
      setWinProbability(wp);
      const maxIdx = Math.max(0, detail.overs - 1);
      const over =
        detail.progress.current_ball > 0
          ? Math.min(maxIdx, detail.progress.current_over + 1)
          : Math.min(maxIdx, detail.progress.current_over);
      const pred = await matchCentreService.getPredictionStatus(
        String(detail.id),
        detail.current_inning,
        over,
        token
      );
      setPredictionStatus(pred);
    } catch {
      // live stream stays connected; next ball or manual retry recovers
    }
  }, [matchRef, token, setMatch, setPlayerStats, setAnalytics, setWinProbability, setPredictionStatus]);

  const loadInitial = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    setWsReady(false);
    resetForMatch(matchRef);

    try {
      const detail = await matchCentreService.getMatch(matchRef, token);
      const pinnedId = String(detail.id);
      const [ballsRes, commRes, sumRes, chatRes, lbRes, statsRes, anRes, wpRes] = await Promise.all([
        matchCentreService.getBalls(pinnedId, 0),
        matchCentreService.getCommentary(pinnedId, { limit: 200 }),
        matchCentreService.getInningsSummaries(pinnedId).catch(() => ({ summaries: [] })),
        matchCentreService.getChatHistory(pinnedId, { limit: 50 }),
        matchCentreService.getLeaderboard(pinnedId),
        matchCentreService.getPlayerStats(pinnedId),
        matchCentreService.getAnalytics(pinnedId),
        matchCentreService.getWinProbability(pinnedId),
      ]);

      setMatch(detail);
      mergeBalls(ballsRes.balls ?? []);
      mergeCommentary(commRes.commentary ?? []);
      mergeInningsSummaries(sumRes.summaries ?? []);
      setChatHistory(chatRes.messages ?? [], Boolean(chatRes.has_more), chatRes.next_before ?? null);
      setLeaderboard(lbRes.leaderboard ?? []);
      setPlayerStats(statsRes);
      setAnalytics(anRes);
      setWinProbability(wpRes);

      const maxIdx = Math.max(0, detail.overs - 1);
      const initialOver =
        detail.progress.current_ball > 0
          ? Math.min(maxIdx, detail.progress.current_over + 1)
          : Math.min(maxIdx, detail.progress.current_over);
      try {
        const predRes = await matchCentreService.getPredictionStatus(
          pinnedId,
          detail.current_inning,
          initialOver,
          token
        );
        setPredictionStatus(predRes);
      } catch {
        setPredictionStatus(null);
      }

      // Open WebSocket ONLY after initial REST ball history establishes latest seq
      setWsReady(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load match data.");
    } finally {
      setIsLoading(false);
    }
  }, [
    matchRef,
    token,
    resetForMatch,
    setMatch,
    mergeBalls,
    mergeCommentary,
    mergeInningsSummaries,
    setChatHistory,
    setLeaderboard,
    setPlayerStats,
    setAnalytics,
    setWinProbability,
    setPredictionStatus,
  ]);

  useEffect(() => {
    let active = true;
    queueMicrotask(() => {
      if (active) {
        void loadInitial();
      }
    });
    return () => {
      active = false;
    };
  }, [loadInitial]);

  const handleLiveBall = useCallback(() => {
    void refreshDerivedData();
  }, [refreshDerivedData]);

  // Single match-level WebSocket hub pinned to the resolved integer match ID
  useMatchWebSocket({
    matchRef: resolvedMatchId,
    enabled: wsReady,
    onBallEvent: handleLiveBall,
  });

  // Bonus A: Opt-in deduplicated wicket browser notifications
  const wicketAlerts = useWicketNotifications(
    match ? `${match.team_a?.short_name ?? "Team A"} vs ${match.team_b?.short_name ?? "Team B"}` : "Match",
    balls
  );

  // Bonus B: Persist last verified scorecard snapshot for offline PWA display
  useEffect(() => {
    if (!match) return;
    saveScorecardSnapshot({
      key: `match-${match.id}`,
      title: `${match.team_a?.name ?? "Team A"} vs ${match.team_b?.name ?? "Team B"}`,
      scoreText: `${match.runs}/${match.wickets} (${match.current_overs} ov)`,
      statusText: match.status,
      savedAt: new Date().toISOString(),
      kind: "simulated",
    });
  }, [match]);

  if (isLoading) {
    return <LoadingState message="Loading live match centre..." />;
  }

  if (error || !match) {
    return (
      <ErrorState
        title="Could not load match"
        message={error ?? "Match data is unavailable."}
        onRetry={() => void loadInitial()}
      />
    );
  }

  return (
    <div className="space-y-5">
      <MatchHeader
        match={match}
        connectionState={connectionState}
        liveSummary={liveAnalyticsSummary}
        onLoadLatestDemo={matchRef === "demo" && match.status === "completed" ? () => void loadInitial() : undefined}
        wicketAlertsSupported={wicketAlerts.supported}
        wicketAlertsEnabled={wicketAlerts.enabled}
        wicketAlertsPermission={wicketAlerts.permission}
        onToggleWicketAlerts={() => void wicketAlerts.toggle()}
      />

      {/* Mobile tab bar — all 5 sections fit cleanly with no horizontal clipping */}
      <div
        role="tablist"
        aria-label="Match centre sections"
        className="grid grid-cols-5 gap-1 rounded-xl border border-navy-700 bg-navy-900/90 p-1 lg:hidden"
      >
        {TABS.map((tab) => {
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setActiveTab(tab.id)}
              className={cn(
                "min-w-0 truncate rounded-lg px-1.5 py-2 text-center text-[11px] font-semibold",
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

      {/* Desktop multi-column broadcast layout / Mobile tabbed visibility */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div
          className={cn(
            "space-y-5 lg:col-span-8",
            activeTab === "live" || activeTab === "scorecard" || activeTab === "analytics"
              ? "block"
              : "hidden lg:block"
          )}
        >
          <div className={cn(activeTab === "scorecard" ? "block" : "hidden lg:block")}>
            <ScorecardPanel match={match} />
          </div>

          <div
            className={cn(
              "grid grid-cols-1 gap-5 xl:grid-cols-2",
              activeTab === "live" ? "grid" : "hidden lg:grid"
            )}
          >
            <BallFeedPanel balls={balls} />
            <CommentaryPanel commentary={commentary} balls={balls} />
          </div>

          {inningsSummaries.length > 0 && (
            <div className={cn(activeTab === "live" || activeTab === "ai" ? "block" : "hidden lg:block")}>
              <InningsSummaryCard summaries={inningsSummaries} />
            </div>
          )}

          <div className={cn("space-y-4", activeTab === "analytics" ? "block" : "hidden lg:block")}>
            <WinProbabilityCard data={winProbability} />
            <AnalyticsPanel
              analytics={analytics}
              liveSummary={liveAnalyticsSummary}
              playerStats={playerStats}
              currentInning={currentInning}
            />
          </div>
        </div>

        <aside
          className={cn(
            "space-y-5 lg:col-span-4",
            activeTab === "fans" || activeTab === "ai" ? "block" : "hidden lg:block"
          )}
        >
          <div className={cn("space-y-5", activeTab === "fans" ? "block" : "hidden lg:block")}>
            <PredictionsPanel
              matchRef={resolvedMatchId}
              innings={currentInning}
              targetOver={targetOver}
              status={predictionStatus}
              leaderboard={leaderboard}
              onRefreshStatus={refreshPredictionStatus}
            />
            <ChatPanel
              matchRef={resolvedMatchId}
              messages={chatMessages}
              hasMore={chatHasMore}
              nextBefore={chatNextBefore}
            />
          </div>

          <div className={cn(activeTab === "ai" ? "block" : "hidden lg:block")}>
            <AskMatchPanel matchRef={resolvedMatchId} />
          </div>
        </aside>
      </div>
    </div>
  );
}

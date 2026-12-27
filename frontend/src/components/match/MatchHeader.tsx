"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowLeft, Bell, BellOff, MapPin, Play, Radio, Wifi, WifiOff } from "lucide-react";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { cn } from "@/lib/cn";
import { formatMatchState, formatMatchStatus } from "@/lib/formatters";
import { ApiError } from "@/services/apiClient";
import { matchCentreService } from "@/services/matchCentreService";
import { useAuthStore } from "@/store/authStore";
import { useToastStore } from "@/store/toastStore";
import type { AnalyticsUpdateSummary, ConnectionState, MatchDetail } from "@/types/match";

interface MatchHeaderProps {
  match: MatchDetail;
  connectionState: ConnectionState;
  liveSummary: AnalyticsUpdateSummary | null;
  onLoadLatestDemo?: () => void;
  wicketAlertsSupported?: boolean;
  wicketAlertsEnabled?: boolean;
  wicketAlertsPermission?: NotificationPermission;
  onToggleWicketAlerts?: () => void;
}

function connectionBadge(state: ConnectionState) {
  switch (state) {
    case "LIVE":
      return {
        label: "LIVE",
        className: "border-pitch-500/50 bg-pitch-500/15 text-pitch-400",
        icon: Radio,
        pulse: true,
      };
    case "CONNECTING":
    case "RECONNECTING":
      return {
        label: "RECONNECTING",
        className: "border-amber-500/50 bg-amber-500/15 text-amber-300",
        icon: Wifi,
        pulse: true,
      };
    default:
      return {
        label: "DISCONNECTED",
        className: "border-red-500/50 bg-red-500/15 text-red-300",
        icon: WifiOff,
        pulse: false,
      };
  }
}

export function MatchHeader({
  match,
  connectionState,
  liveSummary,
  onLoadLatestDemo,
  wicketAlertsSupported,
  wicketAlertsEnabled,
  wicketAlertsPermission,
  onToggleWicketAlerts,
}: MatchHeaderProps) {
  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const pushToast = useToastStore((s) => s.push);

  const [simPending, setSimPending] = useState(false);
  const [simStatus, setSimStatus] = useState<string | null>(null);

  const conn = connectionBadge(connectionState);
  const ConnIcon = conn.icon;

  const currInn = match.scorecard?.innings?.[`inning_${match.current_inning}`] ?? null;
  const displayRuns = liveSummary?.total_runs ?? currInn?.total_runs ?? match.runs;
  const displayWickets = liveSummary?.wickets ?? currInn?.wickets ?? match.wickets;
  const displayOvers = liveSummary?.overs ?? currInn?.overs ?? match.current_overs;
  const displayCrr = liveSummary?.current_run_rate ?? currInn?.current_run_rate ?? match.run_rate;
  const displayRrr = liveSummary?.required_run_rate ?? currInn?.required_run_rate ?? null;
  const target = match.target ?? currInn?.target ?? null;

  const isAdmin = user?.role === "admin";
  const isSimulatedDemo =
    match.public_id === "demo" ||
    match.slug === "demo" ||
    Boolean(match.slug?.startsWith("demo-archive-"));

  const handleStartSimulator = async () => {
    if (!token || simPending) return;
    setSimPending(true);
    try {
      const res = await matchCentreService.startSimulator(match.public_id, token);
      const label = res.status === "already_running" ? "Already running" : "Simulator started";
      setSimStatus(label);
      pushToast({
        variant: "success",
        title: label,
        description: `Match ID: ${res.public_id}`,
      });
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Failed to start simulator.";
      setSimStatus(msg);
      pushToast({ variant: "error", title: "Simulator error", description: msg });
    } finally {
      setSimPending(false);
    }
  };

  return (
    <Card className="overflow-hidden border-navy-600/80 bg-gradient-to-br from-navy-800/95 via-navy-800/90 to-navy-900 p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <Link
            href="/matches"
            className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-slate-300 transition-colors hover:bg-navy-700 hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Matches
          </Link>
          <span className="rounded-full border border-navy-600 bg-navy-900/70 px-2.5 py-0.5 text-[11px] font-bold tracking-wider text-slate-200">
            {formatMatchStatus(match.status)}
          </span>
          {isSimulatedDemo && (
            <span
              data-testid="simulated-match-badge"
              className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-bold tracking-wider text-amber-300"
            >
              SIMULATED
            </span>
          )}
          <span
            data-testid="ws-status-badge"
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-bold tracking-wider",
              conn.className
            )}
          >
            <ConnIcon className={cn("h-3 w-3", conn.pulse && "animate-pulse")} aria-hidden="true" />
            {conn.label}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {match.venue && (
            <span className="inline-flex items-center gap-1 text-xs text-slate-400">
              <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
              {match.venue}
            </span>
          )}
          {wicketAlertsSupported && onToggleWicketAlerts && (
            <Button
              variant="secondary"
              size="sm"
              onClick={onToggleWicketAlerts}
              data-testid="wicket-alerts-toggle"
              aria-pressed={Boolean(wicketAlertsEnabled)}
              title={
                wicketAlertsPermission === "denied"
                  ? "Browser notifications are blocked in site settings"
                  : "Opt in to browser alerts when a wicket falls"
              }
            >
              {wicketAlertsEnabled ? (
                <Bell className="h-3.5 w-3.5 text-pitch-400" aria-hidden="true" />
              ) : (
                <BellOff className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
              )}
              {wicketAlertsEnabled ? "Wicket alerts on" : "Wicket alerts"}
            </Button>
          )}
          {isAdmin && (
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void handleStartSimulator()}
                isLoading={simPending}
                disabled={simPending}
              >
                <Play className="h-3.5 w-3.5" aria-hidden="true" />
                {simPending ? "Starting..." : "Start simulator"}
              </Button>
              {simStatus && (
                <span className="text-xs font-medium text-pitch-400" data-testid="simulator-status">
                  {simStatus}
                </span>
              )}
            </div>
          )}
        </div>
      </div>

      <div className="mt-5 flex flex-col justify-between gap-5 lg:flex-row lg:items-end">
        <div className="space-y-2">
          <p className="text-xs font-semibold uppercase tracking-widest text-slate-400">
            {match.match_type} • {match.overs} overs • {formatMatchState(match.match_state)} • Innings{" "}
            {match.current_inning}
          </p>
          <h1 className="font-display text-2xl font-extrabold text-white sm:text-3xl">
            <span>{match.team_a?.name ?? "Team A"}</span>
            {match.team_a?.short_name && (
              <span className="ml-1.5 text-sm font-semibold text-slate-400">
                ({match.team_a.short_name})
              </span>
            )}
            <span className="mx-2.5 text-slate-500">vs</span>
            <span>{match.team_b?.name ?? "Team B"}</span>
            {match.team_b?.short_name && (
              <span className="ml-1.5 text-sm font-semibold text-slate-400">
                ({match.team_b.short_name})
              </span>
            )}
          </h1>
          {match.result && (
            <div className="flex flex-wrap items-center gap-3">
              <p className="text-sm font-semibold text-pitch-400">{match.result}</p>
              {onLoadLatestDemo && (
                <Button variant="secondary" size="sm" onClick={onLoadLatestDemo}>
                  Load latest demo match
                </Button>
              )}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-end gap-5 rounded-xl border border-navy-700 bg-navy-950/60 px-5 py-3.5">
          <div>
            <p className="text-xs font-medium text-slate-400">
              {match.batting_team?.name ?? currInn?.batting_team_name ?? "Score"}
            </p>
            <p
              className="font-display text-3xl font-black tracking-tight text-pitch-400 sm:text-4xl"
              data-testid="live-score"
            >
              {displayRuns}/{displayWickets}
            </p>
            <p className="text-xs text-slate-300">({displayOvers} ov)</p>
          </div>

          <div className="grid grid-cols-2 gap-x-5 gap-y-1 border-l border-navy-700 pl-4 text-xs sm:grid-cols-3">
            <div>
              <span className="block text-slate-400">CRR</span>
              <span className="font-semibold text-white">{displayCrr.toFixed(2)}</span>
            </div>
            {target !== null && (
              <div>
                <span className="block text-slate-400">Target</span>
                <span className="font-semibold text-sky-300">{target}</span>
              </div>
            )}
            {displayRrr !== null && (
              <div>
                <span className="block text-slate-400">RRR</span>
                <span className="font-semibold text-amber-300">{displayRrr.toFixed(2)}</span>
              </div>
            )}
          </div>
        </div>
      </div>
    </Card>
  );
}

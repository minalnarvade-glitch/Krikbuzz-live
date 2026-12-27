"use client";

import { useRef, useState, useEffect, type FormEvent, type ReactNode } from "react";
import {
  AlertCircle,
  BarChart3,
  CheckCircle2,
  HelpCircle,
  Lock,
  MessageSquare,
  RefreshCw,
  Send,
  Sparkles,
  Trophy,
  Vote,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { cn } from "@/lib/cn";
import { ApiError } from "@/services/apiClient";
import { liveMatchesService } from "@/services/liveMatchesService";
import { useAuthStore } from "@/store/authStore";
import { useToastStore } from "@/store/toastStore";
import type {
  RealChatMessageItem,
  RealLeaderboardEntry,
  RealMatchAnalyticsResponse,
  RealMatchCommentaryResponse,
  RealMatchSummaryResponse,
  RealPredictionStateResponse,
  RealVoteSummaryResponse,
} from "@/types/live";

function SafeChartBox({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const update = () => {
      const r = el.getBoundingClientRect();
      setReady(r.width > 0 && r.height > 0);
    };
    update();
    if (typeof ResizeObserver === "undefined") return;
    const obs = new ResizeObserver(update);
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  return (
    <div ref={ref} className="h-[220px] w-full">
      {ready ? children : null}
    </div>
  );
}

/* ─── Analytics & Fan Sentiment Charts ─────────────────────────────────────── */

interface RealAnalyticsPanelProps {
  externalId: string;
  analytics: RealMatchAnalyticsResponse | null;
  votes: RealVoteSummaryResponse | null;
  onVotesChange: (v: RealVoteSummaryResponse) => void;
}

export function RealAnalyticsPanel({
  externalId,
  analytics,
  votes,
  onVotesChange,
}: RealAnalyticsPanelProps) {
  const token = useAuthStore((s) => s.token);
  const [voting, setVoting] = useState(false);
  const [voteErr, setVoteErr] = useState<string | null>(null);

  const handleVote = async (team: string) => {
    if (!token || voting) return;
    setVoteErr(null);
    setVoting(true);
    try {
      const updated = await liveMatchesService.castVote(externalId, team, token);
      onVotesChange(updated);
    } catch (err) {
      setVoteErr(err instanceof ApiError ? err.message : "Could not record your vote.");
    } finally {
      setVoting(false);
    }
  };

  const [selectedInning, setSelectedInning] = useState<number>(0); // 0 = all innings for snapshot charts; index for over charts
  const innings = analytics?.innings_summary ?? [];
  const oversByInning = analytics?.overs_by_inning ?? [];
  const hasScores = innings.length > 0;
  const voteOptions = votes?.options ?? [];
  const visibleInnings =
    selectedInning === 0 ? innings : innings.filter((i) => i.index === selectedInning);
  const activeOversEntry =
    selectedInning === 0
      ? oversByInning[0] ?? null
      : oversByInning.find((o) => o.index === selectedInning) ?? null;
  const overData = activeOversEntry?.overs ?? [];

  return (
    <div className="space-y-4">
      <Card className="space-y-4 border-navy-700/80">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <BarChart3 className="h-4 w-4 text-pitch-400" aria-hidden="true" />
            <h2 className="font-display text-lg font-bold text-white">Verified Match Analytics</h2>
          </div>
          <span className="rounded-full border border-navy-600 bg-navy-900 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-slate-300">
            {analytics?.over_by_over_available ? "REAL OVER DATA" : "REAL SNAPSHOT DATA"}
          </span>
        </div>

        {/* Innings selector */}
        {(innings.length > 1 || oversByInning.length > 1) && (
          <div
            className="flex flex-wrap items-center gap-1.5"
            role="group"
            aria-label="Analytics innings selector"
          >
            <button
              type="button"
              onClick={() => setSelectedInning(0)}
              className={cn(
                "rounded-lg border px-2.5 py-1 text-xs font-semibold",
                selectedInning === 0
                  ? "border-pitch-400 bg-pitch-500 text-navy-950"
                  : "border-navy-700 bg-navy-900 text-slate-300 hover:border-pitch-500/50"
              )}
            >
              All Innings
            </button>
            {innings.map((inn) => (
              <button
                key={inn.index}
                type="button"
                onClick={() => setSelectedInning(inn.index)}
                className={cn(
                  "rounded-lg border px-2.5 py-1 text-xs font-semibold",
                  selectedInning === inn.index
                    ? "border-pitch-400 bg-pitch-500 text-navy-950"
                    : "border-navy-700 bg-navy-900 text-slate-300 hover:border-pitch-500/50"
                )}
              >
                Inn {inn.index}: {inn.inning}
              </button>
            ))}
          </div>
        )}

        {analytics?.unavailable_reason && (
          <p className="text-xs text-slate-400">{analytics.unavailable_reason}</p>
        )}

        {analytics?.scorecard_available && analytics.boundaries && (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-navy-700 bg-navy-900/70 p-3">
              <p className="text-[11px] uppercase tracking-wider text-slate-400">Boundaries</p>
              <p className="mt-1 font-display text-xl font-extrabold text-white">
                {analytics.boundaries.total}
              </p>
              <p className="text-[11px] text-slate-400">
                {analytics.boundaries.fours} fours • {analytics.boundaries.sixes} sixes
              </p>
            </div>
            <div className="rounded-xl border border-navy-700 bg-navy-900/70 p-3">
              <p className="text-[11px] uppercase tracking-wider text-slate-400">Extras</p>
              <p className="mt-1 font-display text-xl font-extrabold text-white">
                {analytics.extras_total !== null ? analytics.extras_total : "N/A"}
              </p>
              <p className="text-[11px] text-slate-400">
                {analytics.extras_total !== null
                  ? "From cached scorecard"
                  : "Not supplied by provider"}
              </p>
            </div>
          </div>
        )}

        {/* Runs per over & Cumulative runs (strictly verified provider over data only) */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded-xl border border-navy-700/70 bg-navy-900/50 p-3" data-testid="real-runs-per-over">
            <div className="mb-2 flex items-center justify-between gap-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                Runs per over{activeOversEntry ? ` — ${activeOversEntry.inning}` : ""}
              </h3>
              <span className="text-[10px] uppercase tracking-wider text-slate-400">
                {overData.length > 0 ? "Verified overs" : "Unavailable"}
              </span>
            </div>
            {overData.length === 0 ? (
              <p className="py-10 text-center text-xs text-slate-400">
                Over-by-over data unavailable from provider for this match. No random or estimated
                over values are generated.
              </p>
            ) : (
              <SafeChartBox>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={overData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1a2740" />
                    <XAxis
                      dataKey="over"
                      stroke="#94a3b8"
                      fontSize={11}
                      label={{ value: "Over", position: "insideBottom", offset: -2, fill: "#94a3b8", fontSize: 10 }}
                    />
                    <YAxis stroke="#94a3b8" fontSize={11} allowDecimals={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0b1220",
                        borderColor: "#243554",
                        color: "#f8fafc",
                        fontSize: "12px",
                      }}
                      formatter={(val: unknown, name: unknown, props: { payload?: { extras?: number | null; is_incomplete?: boolean } }) => {
                        const extrasNote =
                          props?.payload?.extras !== null && props?.payload?.extras !== undefined
                            ? ` (incl. ${props.payload.extras} extra)`
                            : "";
                        const incNote = props?.payload?.is_incomplete ? " [incomplete]" : "";
                        return [`${String(val)}${extrasNote}${incNote}`, String(name)];
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "11px" }} />
                    <Bar dataKey="runs" fill="#22c55e" radius={[4, 4, 0, 0]} name="Runs" />
                  </BarChart>
                </ResponsiveContainer>
              </SafeChartBox>
            )}
          </div>

          <div className="rounded-xl border border-navy-700/70 bg-navy-900/50 p-3" data-testid="real-cumulative-runs">
            <div className="mb-2 flex items-center justify-between gap-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                Cumulative runs{activeOversEntry ? ` — ${activeOversEntry.inning}` : ""}
              </h3>
              <span className="text-[10px] uppercase tracking-wider text-slate-400">
                {overData.length > 0 ? "Verified overs" : "Unavailable"}
              </span>
            </div>
            {overData.length === 0 ? (
              <p className="py-10 text-center text-xs text-slate-400">
                Cumulative over progression is unavailable because the provider does not supply
                over-by-over or ball-by-ball records for this match.
              </p>
            ) : (
              <SafeChartBox>
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={overData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1a2740" />
                    <XAxis
                      dataKey="over"
                      stroke="#94a3b8"
                      fontSize={11}
                      label={{ value: "Over", position: "insideBottom", offset: -2, fill: "#94a3b8", fontSize: 10 }}
                    />
                    <YAxis stroke="#94a3b8" fontSize={11} allowDecimals={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0b1220",
                        borderColor: "#243554",
                        color: "#f8fafc",
                        fontSize: "12px",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "11px" }} />
                    <Line
                      type="monotone"
                      dataKey="cumulative_runs"
                      stroke="#38bdf8"
                      strokeWidth={2.5}
                      dot={{ r: 3, fill: "#38bdf8" }}
                      name="Cumulative Runs"
                    />
                  </LineChart>
                </ResponsiveContainer>
              </SafeChartBox>
            )}
          </div>
        </div>

        {!hasScores ? (
          <p className="rounded-xl border border-navy-700/70 bg-navy-900/50 py-8 text-center text-xs text-slate-400">
            Match score charts appear once real innings scores are reported by the provider.
          </p>
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="rounded-xl border border-navy-700/70 bg-navy-900/50 p-3">
              <h3 className="mb-2 text-xs font-bold uppercase tracking-wider text-slate-300">
                Runs by Innings (Snapshot)
              </h3>
              <SafeChartBox>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={visibleInnings}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1a2740" />
                    <XAxis dataKey="inning" stroke="#94a3b8" fontSize={10} />
                    <YAxis stroke="#94a3b8" fontSize={11} allowDecimals={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0b1220",
                        borderColor: "#243554",
                        color: "#f8fafc",
                        fontSize: "12px",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "11px" }} />
                    <Bar dataKey="runs" fill="#22c55e" radius={[4, 4, 0, 0]} name="Runs" />
                  </BarChart>
                </ResponsiveContainer>
              </SafeChartBox>
            </div>

            <div className="rounded-xl border border-navy-700/70 bg-navy-900/50 p-3">
              <h3 className="mb-2 text-xs font-bold uppercase tracking-wider text-slate-300">
                Run Rate by Innings (Snapshot)
              </h3>
              <SafeChartBox>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={visibleInnings.filter((i) => i.run_rate !== null)}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1a2740" />
                    <XAxis dataKey="inning" stroke="#94a3b8" fontSize={10} />
                    <YAxis stroke="#94a3b8" fontSize={11} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0b1220",
                        borderColor: "#243554",
                        color: "#f8fafc",
                        fontSize: "12px",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "11px" }} />
                    <Bar dataKey="run_rate" fill="#38bdf8" radius={[4, 4, 0, 0]} name="Run Rate" />
                  </BarChart>
                </ResponsiveContainer>
              </SafeChartBox>
            </div>
          </div>
        )}
      </Card>

      {/* Fan Sentiment Poll & Chart backed by real DB votes */}
      <Card className="space-y-3" data-testid="real-fan-poll">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Vote className="h-4 w-4 text-pitch-400" aria-hidden="true" />
            <h3 className="font-display text-base font-bold text-white">
              Fan Sentiment Poll & Chart
            </h3>
          </div>
          <span className="text-xs text-slate-400">
            {votes?.total_votes ?? 0} real vote(s)
          </span>
        </div>

        {voteErr && (
          <p role="alert" className="text-xs text-red-300">
            {voteErr}
          </p>
        )}

        {voteOptions.length > 0 ? (
          <>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {voteOptions.map((opt) => {
                const selected = votes?.user_vote?.toLowerCase() === opt.team.toLowerCase();
                return (
                  <button
                    key={opt.team}
                    type="button"
                    disabled={!token || !votes?.is_open || voting}
                    onClick={() => void handleVote(opt.team)}
                    className={cn(
                      "flex items-center justify-between rounded-xl border px-3.5 py-2.5 text-left text-xs font-semibold transition-colors disabled:opacity-60",
                      selected
                        ? "border-pitch-400 bg-pitch-500/20 text-white"
                        : "border-navy-600 bg-navy-900 text-slate-200 hover:border-pitch-500/60"
                    )}
                  >
                    <span className="truncate">{opt.team}</span>
                    <span className="ml-2 shrink-0 text-pitch-400">
                      {opt.votes} ({opt.percentage}%)
                    </span>
                  </button>
                );
              })}
            </div>

            {votes && votes.total_votes > 0 ? (
              <SafeChartBox>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={voteOptions}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1a2740" />
                    <XAxis dataKey="team" stroke="#94a3b8" fontSize={11} />
                    <YAxis stroke="#94a3b8" fontSize={11} allowDecimals={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0b1220",
                        borderColor: "#243554",
                        color: "#f8fafc",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="votes" fill="#22c55e" radius={[4, 4, 0, 0]} name="Fan Votes" />
                  </BarChart>
                </ResponsiveContainer>
              </SafeChartBox>
            ) : (
              <p className="py-3 text-center text-xs text-slate-400">
                No fan votes yet. Cast a vote above to populate the real fan sentiment chart.
              </p>
            )}
          </>
        ) : (
          <p className="text-xs text-slate-400">Team options are not available for this fixture.</p>
        )}
      </Card>
    </div>
  );
}

/* ─── AI Insights / Transparent Heuristic Estimate ─────────────────────────── */

export function RealInsightsPanel({ analytics }: { analytics: RealMatchAnalyticsResponse | null }) {
  const wp = analytics?.win_probability;

  return (
    <Card className="space-y-4" data-testid="real-ai-insights">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-pitch-400" aria-hidden="true" />
          <h2 className="font-display text-lg font-bold text-white">AI-Assisted / Heuristic Insights</h2>
        </div>
        <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-amber-300">
          ESTIMATE ONLY
        </span>
      </div>

      {!wp || !wp.available ? (
        <div className="space-y-2 rounded-xl border border-navy-700 bg-navy-900/60 p-4 text-xs text-slate-300">
          <p className="font-semibold text-white">Probability estimate unavailable</p>
          <p>
            {wp?.reason ??
              "Insufficient verified match data to calculate a transparent win probability estimate."}
          </p>
          <p className="text-slate-400">
            {wp?.disclaimer ??
              "We never label fabricated numbers or unsupported heuristics as AI predictions."}
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {wp.teams.map((t) => (
              <div key={t.team} className="rounded-xl border border-navy-700 bg-navy-900/60 p-3.5">
                <p className="truncate text-xs text-slate-400">{t.team}</p>
                <p className="font-display text-2xl font-extrabold text-pitch-400">
                  {t.probability.toFixed(1)}%
                </p>
              </div>
            ))}
          </div>
          {wp.teams.length === 2 && (
            <div className="h-3 w-full overflow-hidden rounded-full bg-navy-700">
              <div
                className="h-full bg-pitch-500"
                style={{ width: `${Math.min(100, Math.max(0, wp.teams[0]!.probability))}%` }}
              />
            </div>
          )}
          <p className="text-xs text-slate-400">{wp.disclaimer}</p>
        </div>
      )}
    </Card>
  );
}

/* ─── Real Match Winner Predictions ────────────────────────────────────────── */

interface RealPredictionsPanelProps {
  externalId: string;
  state: RealPredictionStateResponse | null;
  onUpdated: () => Promise<void>;
}

export function RealPredictionsPanel({ externalId, state, onUpdated }: RealPredictionsPanelProps) {
  const token = useAuthStore((s) => s.token);
  const user = useAuthStore((s) => s.user);
  const pushToast = useToastStore((s) => s.push);

  const [selected, setSelected] = useState<string>("");
  const [submitting, setSubmitting] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const isFan = user?.role === "fan";
  const isOpen = Boolean(state?.is_open);
  const userPick = state?.user_prediction ?? null;
  const disabled = !isOpen || !isFan || !token || Boolean(userPick) || submitting;

  const handleSubmit = async () => {
    if (!token || !selected || disabled) return;
    setErr(null);
    setSubmitting(true);
    try {
      await liveMatchesService.submitPrediction(externalId, selected, token);
      pushToast({
        variant: "success",
        title: "Winner prediction saved",
        description: selected,
      });
      await onUpdated();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Could not submit prediction.");
      await onUpdated();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Card className="space-y-4" data-testid="real-predictions-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-display text-lg font-bold text-white">Match Winner Prediction</h2>
          <p className="text-xs text-slate-400">
            {state?.lock_rule ?? "Open before match start; locks automatically when match begins."}
          </p>
        </div>
        <span
          className={cn(
            "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-bold tracking-wider",
            state?.status === "OPEN"
              ? "border-pitch-500/50 bg-pitch-500/15 text-pitch-400"
              : state?.status === "COMPLETED"
              ? "border-slate-500/40 bg-slate-500/15 text-slate-300"
              : "border-amber-500/50 bg-amber-500/15 text-amber-300"
          )}
        >
          {!isOpen && <Lock className="h-3 w-3" aria-hidden="true" />}
          {state?.status ?? "LOCKED"}
        </span>
      </div>

      {err && (
        <div role="alert" className="flex items-start gap-2 rounded-lg border border-red-500/40 bg-red-950/30 p-2.5 text-xs text-red-200">
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-400" aria-hidden="true" />
          <span>{err}</span>
        </div>
      )}

      {userPick ? (
        <div className="rounded-xl border border-pitch-500/40 bg-pitch-500/10 p-3 text-sm">
          <p className="flex items-center gap-2 font-semibold text-white">
            <CheckCircle2 className="h-4 w-4 text-pitch-400" aria-hidden="true" />
            Your pick: <span className="text-pitch-400">{userPick.predicted_winner}</span>
          </p>
          <p className="mt-1 text-xs text-slate-300">
            Status:{" "}
            {userPick.status === "scored"
              ? userPick.is_correct
                ? `Correct (+${userPick.points_awarded ?? 10} pts)`
                : `Incorrect (${userPick.points_awarded ?? 0} pts)`
              : "Pending verified match result"}
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {(state?.teams ?? []).map((team) => {
              const active = selected === team;
              return (
                <button
                  key={team}
                  type="button"
                  disabled={disabled}
                  onClick={() => setSelected(team)}
                  className={cn(
                    "rounded-xl border px-3 py-2.5 text-sm font-bold transition-colors disabled:cursor-not-allowed disabled:opacity-50",
                    active
                      ? "border-pitch-400 bg-pitch-500 text-navy-950"
                      : "border-navy-600 bg-navy-900 text-slate-200 hover:border-pitch-500/60"
                  )}
                >
                  {team}
                </button>
              );
            })}
          </div>
          {!isOpen && state?.lock_reason && (
            <p className="text-xs text-amber-300">{state.lock_reason}</p>
          )}
          {!state && (
            <p className="text-xs text-slate-400">
              Prediction status is temporarily unavailable. Use Refresh above to try again.
            </p>
          )}
          {!token && isOpen && (
            <p className="text-xs text-slate-300">Log in as a fan to submit your winner prediction.</p>
          )}
          {!isFan && user && (
            <p className="text-xs text-amber-300">Winner predictions are for fan accounts only.</p>
          )}
          <Button
            fullWidth
            size="sm"
            disabled={disabled || !selected}
            isLoading={submitting}
            onClick={() => void handleSubmit()}
          >
            {isOpen ? "Submit winner prediction" : "Predictions locked"}
          </Button>
        </div>
      )}

      {state && state.total_predictions > 0 && (
        <div className="space-y-2 border-t border-navy-700/70 pt-3">
          <p className="text-xs font-semibold text-slate-300">
            Fan picks ({state.total_predictions} total)
          </p>
          <div className="space-y-1.5">
            {state.distribution.map((d) => (
              <div key={d.team} className="space-y-1 text-xs">
                <div className="flex justify-between text-slate-300">
                  <span>{d.team}</span>
                  <span>
                    {d.count} ({d.percentage}%)
                  </span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-navy-800">
                  <div className="h-full bg-pitch-500" style={{ width: `${d.percentage}%` }} />
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </Card>
  );
}

/* ─── Real Match & Overall Leaderboard ─────────────────────────────────────── */

interface RealLeaderboardPanelProps {
  matchBoard: RealLeaderboardEntry[];
  overallBoard: RealLeaderboardEntry[];
  matchPending?: number;
  overallPending?: number;
  onRefresh?: () => Promise<void>;
}

export function RealLeaderboardPanel({
  matchBoard,
  overallBoard,
  matchPending = 0,
  overallPending = 0,
  onRefresh,
}: RealLeaderboardPanelProps) {
  const [scope, setScope] = useState<"match" | "overall">("match");
  const [refreshing, setRefreshing] = useState(false);
  const rows = scope === "match" ? matchBoard : overallBoard;
  const pendingCount = scope === "match" ? matchPending : overallPending;

  const handleRefresh = async () => {
    if (!onRefresh || refreshing) return;
    setRefreshing(true);
    try {
      await onRefresh();
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <Card className="space-y-3" data-testid="real-leaderboard-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Trophy className="h-4 w-4 text-pitch-400" aria-hidden="true" />
          <h2 className="font-display text-lg font-bold text-white">Real-Match Leaderboard</h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-navy-700 bg-navy-900 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setScope("match")}
              className={cn(
                "rounded-md px-2.5 py-1 font-semibold",
                scope === "match" ? "bg-pitch-500 text-navy-950" : "text-slate-300"
              )}
            >
              This Match
            </button>
            <button
              type="button"
              onClick={() => setScope("overall")}
              className={cn(
                "rounded-md px-2.5 py-1 font-semibold",
                scope === "overall" ? "bg-pitch-500 text-navy-950" : "text-slate-300"
              )}
            >
              All Real Matches
            </button>
          </div>
          {onRefresh && (
            <Button variant="secondary" size="sm" isLoading={refreshing} onClick={() => void handleRefresh()}>
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Refresh
            </Button>
          )}
        </div>
      </div>
      <p className="text-xs text-slate-400">
        Points are awarded (+10) only once a verified match result is recorded. Separate from Demo Mode.
      </p>
      {rows.length === 0 ? (
        <div className="space-y-1 rounded-xl border border-navy-700/70 bg-navy-900/50 py-6 text-center text-xs text-slate-400">
          <p className="font-semibold text-slate-200">
            {scope === "match"
              ? "No scored predictions for this match yet."
              : "No scored real-match predictions yet."}
          </p>
          <p>
            {pendingCount > 0
              ? `${pendingCount} prediction(s) waiting for a verified completed match result.`
              : "Be the first to predict an upcoming real match to join this leaderboard."}
          </p>
        </div>
      ) : (
        <ol className="divide-y divide-navy-700/60">
          {rows.map((e) => (
            <li key={`${e.rank}-${e.name}`} className="flex items-center justify-between gap-2 py-2.5 text-sm">
              <div className="flex min-w-0 items-center gap-2.5">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-navy-700 text-xs font-bold text-white">
                  {e.rank}
                </span>
                <div className="min-w-0">
                  <p className="truncate font-medium text-white">{e.name}</p>
                  <p className="text-[11px] text-slate-400">
                    {e.correct} correct • {e.total_predictions} total
                  </p>
                </div>
              </div>
              <span className="font-display text-sm font-bold text-pitch-400">{e.points} pts</span>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

/* ─── Real-Match AI / Match-State Commentary ───────────────────────────────── */

interface RealCommentaryPanelProps {
  commentary: RealMatchCommentaryResponse | null;
  onRefresh: () => Promise<void>;
}

export function RealCommentaryPanel({ commentary, onRefresh }: RealCommentaryPanelProps) {
  const [refreshing, setRefreshing] = useState(false);

  const handleRefresh = async () => {
    if (refreshing) return;
    setRefreshing(true);
    try {
      await onRefresh();
    } finally {
      setRefreshing(false);
    }
  };

  const entries = commentary?.entries ?? [];
  const isGemini = commentary?.provider_used === "gemini";
  const hasBallByBall = Boolean(commentary?.ball_by_ball_available);

  return (
    <Card className="space-y-4" data-testid="real-commentary-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Sparkles className="h-4 w-4 text-pitch-400" aria-hidden="true" />
          <h2 className="font-display text-lg font-bold text-white">
            {commentary?.label ?? "AI Commentary"}
          </h2>
          <span
            className={cn(
              "rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider",
              hasBallByBall
                ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                : isGemini
                ? "border-pitch-500/50 bg-pitch-500/15 text-pitch-300"
                : "border-sky-500/40 bg-sky-500/10 text-sky-300"
            )}
          >
            {hasBallByBall
              ? "REAL DELIVERY COMMENTARY"
              : isGemini
              ? "AI MATCH-STATE (GEMINI)"
              : "MATCH-STATE (FALLBACK)"}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-[11px] text-slate-400" data-testid="real-commentary-count">
            {entries.length} {hasBallByBall ? "line(s)" : "snapshot(s)"}
          </span>
          <Button variant="secondary" size="sm" isLoading={refreshing} onClick={() => void handleRefresh()}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh Commentary
          </Button>
        </div>
      </div>

      <p className="text-xs text-slate-400">
        {hasBallByBall
          ? "Grounded in verified ball-by-ball deliveries from the provider."
          : "Generated strictly from this real match's verified score, innings, wickets, overs, and cached scorecard. Delivery-by-delivery data is unavailable on the current CricketData Free plan — match-state snapshots are never disguised as fake balls."}
      </p>

      {!commentary?.available || entries.length === 0 ? (
        <div
          data-testid="real-commentary-unavailable"
          className="space-y-1.5 rounded-xl border border-navy-700 bg-navy-900/60 p-4 text-xs text-slate-300"
        >
          <p className="font-semibold text-white">Commentary unavailable</p>
          <p>
            {commentary?.unavailable_reason ??
              "Insufficient verified match data is cached yet to generate grounded match-state commentary."}
          </p>
        </div>
      ) : (
        <ul
          className="max-h-[380px] space-y-2.5 overflow-y-auto pr-1"
          data-testid="real-commentary-list"
        >
          {entries.map((entry, idx) => {
            const isLatest = idx === 0;
            const entryIsGemini = entry.source_provider === "gemini";
            return (
              <li
                key={entry.id}
                className={cn(
                  "space-y-1.5 rounded-xl border px-3.5 py-3 text-sm",
                  isLatest
                    ? "border-pitch-500/60 bg-pitch-500/10 text-white"
                    : "border-navy-700/70 bg-navy-900/50 text-slate-200"
                )}
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-semibold text-pitch-400">
                      {entry.source_label}
                    </span>
                    <span
                      className={cn(
                        "rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase",
                        entryIsGemini
                          ? "border-pitch-500/40 bg-pitch-500/10 text-pitch-300"
                          : "border-amber-500/40 bg-amber-500/10 text-amber-200"
                      )}
                    >
                      {entryIsGemini ? "Gemini" : "Fallback"}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    {entry.created_at && (
                      <span className="text-[10px] text-slate-400">
                        {new Date(entry.created_at).toLocaleString()}
                      </span>
                    )}
                    {isLatest && (
                      <span className="rounded bg-pitch-500/20 px-1.5 py-0.5 text-[10px] font-bold text-pitch-300">
                        LATEST
                      </span>
                    )}
                  </div>
                </div>
                <p className="leading-relaxed">{entry.text}</p>
                <p className="text-[11px] text-slate-400">
                  Score context: {entry.score_snapshot_text}
                </p>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

/* ─── Real Match Isolated Fan Chat Room ────────────────────────────────────── */

interface RealChatPanelProps {
  externalId: string;
  messages: RealChatMessageItem[];
  wsConnected: boolean;
  onMessageAdded: (m: RealChatMessageItem) => void;
}

export function RealChatPanel({
  externalId,
  messages,
  wsConnected,
  onMessageAdded,
}: RealChatPanelProps) {
  const token = useAuthStore((s) => s.token);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || sending) return;
    const cleaned = text.trim();
    if (!cleaned) {
      setErr("Enter a message before sending.");
      return;
    }
    setErr(null);
    setSending(true);
    try {
      const saved = await liveMatchesService.postChat(externalId, cleaned, token);
      onMessageAdded(saved);
      setText("");
    } catch (error) {
      if (error instanceof ApiError) {
        if (error.status === 429) {
          setErr(`Rate limit reached: ${error.message}`);
        } else if (error.status === 422) {
          setErr(
            error.message.toLowerCase().includes("moderation")
              ? error.message
              : `Moderation blocked: ${error.message}`
          );
        } else {
          setErr(error.message);
        }
      } else {
        setErr("Failed to send message.");
      }
    } finally {
      setSending(false);
    }
  };

  return (
    <Card className="space-y-3" data-testid="real-chat-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <MessageSquare className="h-4 w-4 text-pitch-400" aria-hidden="true" />
          <h2 className="font-display text-lg font-bold text-white">Real-Match Fan Chat</h2>
        </div>
        <span className="text-[11px] text-slate-400">
          {wsConnected ? "Live room" : "Connecting"} • Moderated • 5 / 10s
        </span>
      </div>

      <div className="max-h-[320px] min-h-[160px] space-y-2 overflow-y-auto rounded-xl border border-navy-700/70 bg-navy-950/50 p-3">
        {messages.length === 0 ? (
          <p className="py-8 text-center text-xs text-slate-400">
            No messages yet in this match room.
          </p>
        ) : (
          messages.map((m) => (
            <div key={m.id} className="space-y-0.5 rounded-lg bg-navy-800/80 px-3 py-2 text-sm">
              <p className="font-semibold text-pitch-400">{m.user_name || m.name}</p>
              <p className="break-words text-slate-100">{m.text}</p>
            </div>
          ))
        )}
      </div>

      {err && (
        <div role="alert" className="flex items-start gap-2 rounded-lg border border-red-500/40 bg-red-950/30 p-2.5 text-xs text-red-200">
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-400" aria-hidden="true" />
          <span>{err}</span>
        </div>
      )}

      <form onSubmit={handleSubmit} className="flex gap-2">
        <input
          type="text"
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={500}
          placeholder={token ? "Discuss this real match..." : "Log in to chat"}
          aria-label="Real match chat message"
          disabled={!token || sending}
          className="min-w-0 flex-1 rounded-lg border border-navy-600 bg-navy-900 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-pitch-400 focus:outline-none disabled:opacity-50"
        />
        <Button type="submit" size="sm" isLoading={sending} disabled={!token || sending}>
          <Send className="h-4 w-4" aria-hidden="true" />
          <span className="sr-only sm:not-sr-only">Send</span>
        </Button>
      </form>
    </Card>
  );
}

/* ─── Snapshot Summary & Grounded Ask the Match ────────────────────────────── */

const REAL_QUICK_QUESTIONS = [
  "What is the score?",
  "What is the match status?",
  "Who is the top batter?",
  "What is the fan poll?",
  "Is ball-by-ball available?",
];

export function RealSummaryAskPanel({
  externalId,
  summary,
}: {
  externalId: string;
  summary: RealMatchSummaryResponse | null;
}) {
  const token = useAuthStore((s) => s.token);
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [turns, setTurns] = useState<Array<{ q: string; a: string; grounded: boolean }>>([]);

  const ask = async (raw: string) => {
    const cleaned = raw.trim();
    if (!token || !cleaned || asking) return;
    setAsking(true);
    setQuestion("");
    try {
      const res = await liveMatchesService.askMatch(externalId, cleaned, token);
      setTurns((prev) => [...prev, { q: cleaned, a: res.answer, grounded: res.sources.grounded }]);
    } catch (e) {
      setTurns((prev) => [
        ...prev,
        { q: cleaned, a: e instanceof ApiError ? e.message : "Could not answer right now.", grounded: false },
      ]);
    } finally {
      setAsking(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card className="space-y-3" data-testid="real-snapshot-summary">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-pitch-400" aria-hidden="true" />
            <h2 className="font-display text-lg font-bold text-white">
              {summary?.label ?? "Snapshot Summary (No ball-by-ball feed)"}
            </h2>
          </div>
          <span className="rounded-full border border-navy-600 bg-navy-900 px-2 py-0.5 text-[10px] font-bold uppercase text-slate-300">
            VERIFIED FACTS
          </span>
        </div>
        <ul className="space-y-1.5 text-sm text-slate-200">
          {(summary?.highlights ?? ["No verified summary snapshot available yet."]).map((line, i) => (
            <li key={i} className="rounded-lg border border-navy-700/70 bg-navy-900/50 px-3 py-2">
              {line}
            </li>
          ))}
        </ul>
      </Card>

      <Card className="space-y-3" data-testid="real-ask-panel">
        <div className="flex items-center gap-2">
          <HelpCircle className="h-4 w-4 text-pitch-400" aria-hidden="true" />
          <h3 className="font-display text-base font-bold text-white">Ask the Match</h3>
        </div>
        <p className="text-xs text-slate-400">
          Strictly grounded in this real match&apos;s cached provider snapshot, scorecard, and fan poll.
        </p>
        <div className="flex flex-wrap gap-1.5">
          {REAL_QUICK_QUESTIONS.map((q) => (
            <button
              key={q}
              type="button"
              disabled={!token || asking}
              onClick={() => void ask(q)}
              className="rounded-full border border-navy-600 bg-navy-900 px-2.5 py-1 text-[11px] text-slate-300 hover:border-pitch-500/60 hover:text-white disabled:opacity-50"
            >
              {q}
            </button>
          ))}
        </div>
        {turns.length > 0 && (
          <div className="space-y-2">
            {turns.map((t, i) => (
              <div key={i} className="space-y-1 rounded-xl border border-navy-700 bg-navy-900/60 p-3 text-xs">
                <p className="font-semibold text-white">Q: {t.q}</p>
                <p className={t.grounded ? "text-slate-200" : "text-amber-300"}>{t.a}</p>
              </div>
            ))}
          </div>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void ask(question);
          }}
          className="flex gap-2"
        >
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={token ? "Ask about score, status, venue, poll..." : "Log in to ask"}
            aria-label="Ask real match question"
            disabled={!token || asking}
            className="min-w-0 flex-1 rounded-lg border border-navy-600 bg-navy-900 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-pitch-400 focus:outline-none disabled:opacity-50"
          />
          <Button type="submit" size="sm" isLoading={asking} disabled={!token || asking || !question.trim()}>
            Ask
          </Button>
        </form>
      </Card>
    </div>
  );
}

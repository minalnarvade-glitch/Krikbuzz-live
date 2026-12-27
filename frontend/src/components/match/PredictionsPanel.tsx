"use client";

import { useState } from "react";
import { AlertCircle, CheckCircle2, Lock, Trophy } from "lucide-react";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { cn } from "@/lib/cn";
import { ApiError } from "@/services/apiClient";
import { matchCentreService } from "@/services/matchCentreService";
import { useAuthStore } from "@/store/authStore";
import { useToastStore } from "@/store/toastStore";
import type { LeaderboardEntry, PredictionBucket, PredictionStatusResponse } from "@/types/match";

const BUCKETS: PredictionBucket[] = ["0-5", "6-10", "11+"];

interface PredictionsPanelProps {
  matchRef: string;
  innings: number;
  targetOver: number;
  status: PredictionStatusResponse | null;
  leaderboard: LeaderboardEntry[];
  onRefreshStatus: () => Promise<void>;
}

function statusBadgeClasses(state: string): string {
  switch (state) {
    case "OPEN":
      return "border-pitch-500/50 bg-pitch-500/15 text-pitch-400";
    case "SCORED":
      return "border-sky-500/50 bg-sky-500/15 text-sky-300";
    case "COMPLETED":
      return "border-slate-500/40 bg-slate-500/15 text-slate-300";
    default:
      return "border-amber-500/50 bg-amber-500/15 text-amber-300";
  }
}

export function PredictionsPanel({
  matchRef,
  innings,
  targetOver,
  status,
  leaderboard,
  onRefreshStatus,
}: PredictionsPanelProps) {
  const token = useAuthStore((s) => s.token);
  const user = useAuthStore((s) => s.user);
  const pushToast = useToastStore((s) => s.push);

  const [selected, setSelected] = useState<PredictionBucket | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const serverStatus = status?.status ?? "LOCKED";
  const isOpen = Boolean(status?.is_open);
  const userPick = status?.user_prediction ?? null;
  const isFan = user?.role === "fan";
  const controlsDisabled = !isOpen || Boolean(userPick) || !token || !isFan || submitting;

  const handleSubmit = async () => {
    if (!token || !selected || controlsDisabled) return;
    setError(null);
    setSubmitting(true);
    try {
      await matchCentreService.submitPrediction(
        matchRef,
        { innings, over: targetOver, bucket: selected },
        token
      );
      pushToast({
        variant: "success",
        title: "Prediction locked in",
        description: `Over ${targetOver + 1} (${selected} runs)`,
      });
      await onRefreshStatus();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Failed to submit prediction.";
      setError(msg);
      await onRefreshStatus();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-display text-lg font-bold text-white">Next-over prediction</h2>
            <p className="text-xs text-slate-400">
              Innings {innings} • Over {targetOver + 1} (exact: 10 pts, adjacent: 3 pts)
            </p>
          </div>
          <span
            data-testid="prediction-status-badge"
            className={cn(
              "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-bold tracking-wider",
              statusBadgeClasses(serverStatus)
            )}
          >
            {!isOpen && serverStatus !== "SCORED" && <Lock className="h-3 w-3" aria-hidden="true" />}
            {serverStatus}
          </span>
        </div>

        {error && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-lg border border-red-500/40 bg-red-950/30 p-2.5 text-xs text-red-200"
          >
            <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-400" aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        {userPick ? (
          <div className="rounded-xl border border-pitch-500/40 bg-pitch-500/10 p-3 text-sm">
            <div className="flex items-center gap-2 font-semibold text-white">
              <CheckCircle2 className="h-4 w-4 text-pitch-400" aria-hidden="true" />
              Your pick: <span className="text-pitch-400">{userPick.bucket} runs</span>
            </div>
            <p className="mt-1 text-xs text-slate-300">
              Status: {userPick.status}
              {userPick.actual_runs !== null && ` • Actual: ${userPick.actual_runs} runs`}
              {userPick.points !== null && ` • Points: ${userPick.points}`}
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            <div className="grid grid-cols-3 gap-2" role="group" aria-label="Run buckets">
              {BUCKETS.map((bucket) => {
                const active = selected === bucket;
                return (
                  <button
                    key={bucket}
                    type="button"
                    disabled={controlsDisabled}
                    aria-pressed={active}
                    onClick={() => setSelected(bucket)}
                    className={cn(
                      "rounded-xl border py-2.5 text-sm font-bold transition-colors disabled:cursor-not-allowed disabled:opacity-50",
                      active
                        ? "border-pitch-400 bg-pitch-500 text-navy-950"
                        : "border-navy-600 bg-navy-900 text-slate-200 hover:border-pitch-500/60"
                    )}
                  >
                    {bucket}
                  </button>
                );
              })}
            </div>

            {!isFan && user && (
              <p className="text-xs text-amber-300">
                Predictions are available for fan accounts only.
              </p>
            )}

            <Button
              fullWidth
              size="sm"
              disabled={controlsDisabled || !selected}
              isLoading={submitting}
              onClick={() => void handleSubmit()}
            >
              {submitting ? "Submitting..." : isOpen ? "Submit prediction" : "Predictions locked"}
            </Button>
          </div>
        )}
      </Card>

      <Card className="space-y-3">
        <div className="flex items-center gap-2">
          <Trophy className="h-4 w-4 text-pitch-400" aria-hidden="true" />
          <h3 className="font-display text-base font-bold text-white">Leaderboard</h3>
        </div>

        {leaderboard.length === 0 ? (
          <p className="py-4 text-center text-xs text-slate-400">
            No scored predictions yet for this match.
          </p>
        ) : (
          <ol className="divide-y divide-navy-700/60" data-testid="leaderboard-list">
            {leaderboard.map((entry) => (
              <li key={`${entry.rank}-${entry.name}`} className="flex items-center justify-between gap-2 py-2.5 text-sm">
                <div className="flex min-w-0 items-center gap-2.5">
                  <span
                    className={cn(
                      "flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold",
                      entry.rank === 1
                        ? "bg-pitch-500 text-navy-950"
                        : "bg-navy-700 text-slate-200"
                    )}
                  >
                    {entry.rank}
                  </span>
                  <div className="min-w-0">
                    <p className="truncate font-medium text-white">{entry.name}</p>
                    <p className="text-[11px] text-slate-400">
                      {entry.correct} exact • {entry.adjacent} close • {entry.total_predictions} total
                    </p>
                  </div>
                </div>
                <span className="shrink-0 font-display text-sm font-bold text-pitch-400">
                  {entry.points} pts
                </span>
              </li>
            ))}
          </ol>
        )}
      </Card>
    </div>
  );
}

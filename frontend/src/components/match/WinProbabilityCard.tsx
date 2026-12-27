"use client";

import { TrendingUp } from "lucide-react";

import { Card } from "@/components/ui/Card";
import type { WinProbabilityResponse } from "@/types/match";

interface WinProbabilityCardProps {
  data: WinProbabilityResponse | null;
}

export function WinProbabilityCard({ data }: WinProbabilityCardProps) {
  return (
    <Card className="space-y-3" data-testid="win-probability-card">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <TrendingUp className="h-4 w-4 text-pitch-400" aria-hidden="true" />
          <h2 className="font-display text-base font-bold text-white">Win Probability</h2>
        </div>
        {data && (
          <span className="rounded bg-navy-700 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-slate-300">
            {data.method}
          </span>
        )}
      </div>

      {!data || !data.available || data.team_a_probability === null || data.team_b_probability === null ? (
        <div className="rounded-xl border border-navy-700/70 bg-navy-900/60 p-3 text-xs text-slate-400">
          {data?.reason === "first_innings_no_target"
            ? "Unavailable during the first innings (no chase target yet)."
            : "Win probability estimate is currently unavailable for this match state."}
        </div>
      ) : (
        <div className="space-y-2.5">
          <div className="flex items-end justify-between text-sm">
            <div>
              <p className="text-xs text-slate-400">{data.team_a_name}</p>
              <p className="font-display text-xl font-extrabold text-pitch-400">
                {data.team_a_probability.toFixed(1)}%
              </p>
            </div>
            <div className="text-right">
              <p className="text-xs text-slate-400">{data.team_b_name}</p>
              <p className="font-display text-xl font-extrabold text-sky-400">
                {data.team_b_probability.toFixed(1)}%
              </p>
            </div>
          </div>

          <div
            className="flex h-3 w-full overflow-hidden rounded-full bg-navy-900"
            role="img"
            aria-label={`${data.team_a_name} ${data.team_a_probability.toFixed(1)}% vs ${data.team_b_name} ${data.team_b_probability.toFixed(1)}%`}
          >
            <div
              className="bg-pitch-500 transition-all duration-300"
              style={{ width: `${Math.max(0, Math.min(100, data.team_a_probability))}%` }}
            />
            <div
              className="bg-sky-500 transition-all duration-300"
              style={{ width: `${Math.max(0, Math.min(100, data.team_b_probability))}%` }}
            />
          </div>

          {typeof data.runs_needed === "number" && typeof data.balls_remaining === "number" && (
            <p className="text-xs text-slate-300">
              Needs {data.runs_needed} run(s) from {data.balls_remaining} ball(s)
              {typeof data.wickets_remaining === "number" ? ` • ${data.wickets_remaining} wkt(s) in hand` : ""}
            </p>
          )}
        </div>
      )}

      <p className="text-[11px] leading-snug text-slate-400">
        Estimated win probability — heuristic model, not a guaranteed prediction.
      </p>
    </Card>
  );
}

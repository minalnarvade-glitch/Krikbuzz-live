"use client";

import { Card } from "@/components/ui/Card";
import { cn } from "@/lib/cn";
import type { BallEventPayload } from "@/types/match";

interface BallFeedPanelProps {
  balls: BallEventPayload[];
}

function ballBadge(ball: BallEventPayload): { label: string; className: string } {
  if (ball.is_wicket) {
    return { label: "W", className: "bg-red-500 text-white border-red-400" };
  }
  if (ball.extras.wide) {
    return {
      label: ball.extra_runs > 1 ? `${ball.extra_runs}WD` : "WD",
      className: "bg-amber-500/20 text-amber-300 border-amber-500/50",
    };
  }
  if (ball.extras.no_ball) {
    return {
      label: ball.runs > 0 ? `NB+${ball.runs}` : "NB",
      className: "bg-amber-500/20 text-amber-300 border-amber-500/50",
    };
  }
  if (ball.extras.bye) {
    return {
      label: `${ball.runs}B`,
      className: "bg-sky-500/20 text-sky-300 border-sky-500/50",
    };
  }
  if (ball.extras.leg_bye) {
    return {
      label: `${ball.runs}LB`,
      className: "bg-sky-500/20 text-sky-300 border-sky-500/50",
    };
  }
  if (ball.runs === 6) {
    return { label: "6", className: "bg-pitch-500 text-navy-950 border-pitch-400" };
  }
  if (ball.runs === 4) {
    return { label: "4", className: "bg-sky-500 text-navy-950 border-sky-400" };
  }
  if (ball.runs === 0) {
    return { label: "•", className: "bg-navy-700 text-slate-300 border-navy-600" };
  }
  return { label: String(ball.runs), className: "bg-navy-700/90 text-white border-navy-600" };
}

export function BallFeedPanel({ balls }: BallFeedPanelProps) {
  const recent = [...balls].reverse().slice(0, 24);
  const latestBall = recent[0] ?? null;

  const currentOverBalls = latestBall
    ? balls.filter((b) => b.innings === latestBall.innings && b.over === latestBall.over)
    : [];

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-display text-lg font-bold text-white">Ball-by-ball feed</h2>
        {latestBall && (
          <span className="text-xs font-medium text-slate-400">
            Innings {latestBall.innings} • Over {latestBall.over + 1} • Seq #{latestBall.seq}
          </span>
        )}
      </div>

      {currentOverBalls.length > 0 && (
        <div className="rounded-xl border border-navy-700 bg-navy-900/70 p-3">
          <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Current over ({currentOverBalls[0]!.over + 1})
          </p>
          <div className="flex flex-wrap items-center gap-2">
            {currentOverBalls.map((b) => {
              const badge = ballBadge(b);
              const isLatest = latestBall?.seq === b.seq;
              return (
                <span
                  key={b.seq}
                  className={cn(
                    "inline-flex h-8 min-w-[2rem] items-center justify-center rounded-full border px-2 text-xs font-bold",
                    badge.className,
                    isLatest && "ring-2 ring-pitch-400 ring-offset-2 ring-offset-navy-900"
                  )}
                  title={`Over ${b.over}.${b.ball} • ${b.score}`}
                >
                  {badge.label}
                </span>
              );
            })}
          </div>
        </div>
      )}

      {recent.length === 0 ? (
        <p className="py-6 text-center text-sm text-slate-400">
          No deliveries recorded yet. Live balls will appear here automatically.
        </p>
      ) : (
        <ul className="max-h-[400px] space-y-2 overflow-y-auto pr-1" data-testid="ball-feed-list">
          {recent.map((ball, idx) => {
            const badge = ballBadge(ball);
            const isLatest = idx === 0;
            const prev = recent[idx + 1];
            const overChanged = prev && (prev.over !== ball.over || prev.innings !== ball.innings);
            return (
              <li key={ball.seq} className="space-y-2">
                <div
                  className={cn(
                    "flex items-center justify-between gap-3 rounded-xl border px-3 py-2.5 text-sm",
                    isLatest
                      ? "border-pitch-500/60 bg-pitch-500/10"
                      : "border-navy-700/70 bg-navy-900/50"
                  )}
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <span
                      className={cn(
                        "inline-flex h-8 min-w-[2.25rem] shrink-0 items-center justify-center rounded-full border px-1.5 text-xs font-bold",
                        badge.className
                      )}
                    >
                      {badge.label}
                    </span>
                    <div className="min-w-0">
                      <p className="truncate font-medium text-white">
                        {ball.bowler_name ?? "Bowler"} to {ball.batsman_name ?? "Batter"}
                      </p>
                      <p className="text-xs text-slate-400">
                        {ball.overs} ov • Inn {ball.innings}
                        {ball.is_wicket && ball.dismissal_type
                          ? ` • ${ball.dismissal_type.replace(/_/g, " ")}`
                          : ""}
                        {ball.is_free_hit ? " • Free Hit" : ""}
                      </p>
                    </div>
                  </div>
                  <div className="shrink-0 text-right">
                    <span className="font-display text-sm font-bold text-slate-100">
                      {ball.score}
                    </span>
                    <span className="block text-[10px] text-slate-500">#{ball.seq}</span>
                  </div>
                </div>
                {overChanged && (
                  <div className="flex items-center gap-2 px-1 text-[10px] font-semibold uppercase tracking-widest text-slate-500">
                    <span className="h-px flex-1 bg-navy-700" />
                    End of Over {prev.over + 1}
                    <span className="h-px flex-1 bg-navy-700" />
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

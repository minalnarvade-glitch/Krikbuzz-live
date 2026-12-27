"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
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

/**
 * Only mounts Recharts ResponsiveContainer once the wrapper actually has positive dimensions.
 * Prevents Recharts `width(0) and height(0)` console warnings when parent mobile tabs are hidden.
 */
function MeasuredChartBox({ children }: { children: ReactNode }) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const update = () => {
      const rect = el.getBoundingClientRect();
      setReady(rect.width > 0 && rect.height > 0);
    };

    update();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  return (
    <div ref={containerRef} className="h-[220px] w-full">
      {ready ? children : null}
    </div>
  );
}

import { Card } from "@/components/ui/Card";
import type {
  AnalyticsUpdateSummary,
  MatchAnalyticsResponse,
  PlayerStatsInnings,
  PlayerStatsResponse,
} from "@/types/match";

interface AnalyticsPanelProps {
  analytics: MatchAnalyticsResponse | null;
  liveSummary: AnalyticsUpdateSummary | null;
  playerStats: PlayerStatsResponse | null;
  currentInning: number;
}

function resolveStatsForInnings(
  stats: PlayerStatsResponse | null,
  inning: number
): PlayerStatsInnings | null {
  if (!stats) return null;
  if (typeof stats.innings === "number") {
    return {
      batting_team_name: stats.batting_team_name,
      bowling_team_name: stats.bowling_team_name,
      batsmen: stats.batsmen ?? [],
      bowlers: stats.bowlers ?? [],
    };
  }
  return stats.innings[`inning_${inning}`] ?? null;
}

export function AnalyticsPanel({
  analytics,
  liveSummary,
  playerStats,
  currentInning,
}: AnalyticsPanelProps) {
  const inn = analytics?.innings?.[`inning_${currentInning}`] ?? null;
  const stats = resolveStatsForInnings(playerStats, currentInning);

  const boundaries = liveSummary?.boundaries ?? inn?.boundaries ?? { fours: 0, sixes: 0, total: 0 };
  const extras = liveSummary?.extras ?? inn?.extras ?? { total: 0, wides: 0, no_balls: 0, byes: 0, leg_byes: 0 };
  const crr = liveSummary?.current_run_rate ?? inn?.current_run_rate ?? 0;
  const rrr = liveSummary?.required_run_rate ?? inn?.required_run_rate ?? null;
  const breakdown = inn?.overs_breakdown ?? [];
  const fow = inn?.fall_of_wickets ?? [];

  return (
    <div className="space-y-4">
      {/* Compact metrics strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Card className="p-4">
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Run Rate</p>
          <p className="mt-1 font-display text-2xl font-extrabold text-pitch-400">
            {crr.toFixed(2)}
          </p>
          {rrr !== null && (
            <p className="text-[11px] text-amber-300">RRR: {rrr.toFixed(2)}</p>
          )}
        </Card>
        <Card className="p-4">
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Boundaries</p>
          <p className="mt-1 font-display text-2xl font-extrabold text-white">
            {boundaries.total}
          </p>
          <p className="text-[11px] text-slate-400">
            {boundaries.fours} fours • {boundaries.sixes} sixes
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Extras</p>
          <p className="mt-1 font-display text-2xl font-extrabold text-white">{extras.total}</p>
          <p className="text-[11px] text-slate-400">
            {extras.wides}w {extras.no_balls}nb {extras.byes}b {extras.leg_byes}lb
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Powerplay</p>
          <p className="mt-1 font-display text-2xl font-extrabold text-sky-400">
            {inn ? `${inn.powerplay.runs}/${inn.powerplay.wickets}` : "—"}
          </p>
          <p className="text-[11px] text-slate-400">
            {inn ? `First ${inn.powerplay.overs_limit} ov • RR ${inn.powerplay.run_rate.toFixed(2)}` : "No data yet"}
          </p>
        </Card>
      </div>

      {/* Charts — derived strictly from persisted ball events */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-display text-base font-bold text-white">Runs per over</h3>
            <span className="text-[10px] uppercase tracking-wider text-slate-400">Live data</span>
          </div>
          {breakdown.length === 0 ? (
            <p className="py-12 text-center text-xs text-slate-400">
              No completed or active overs yet.
            </p>
          ) : (
            <MeasuredChartBox>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={breakdown}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1a2740" />
                  <XAxis dataKey="over" stroke="#94a3b8" fontSize={12} label={{ value: "Over", position: "insideBottom", offset: -2, fill: "#94a3b8", fontSize: 10 }} />
                  <YAxis stroke="#94a3b8" fontSize={12} allowDecimals={false} />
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
            </MeasuredChartBox>
          )}
        </Card>

        <Card className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-display text-base font-bold text-white">Cumulative runs</h3>
            <span className="text-[10px] uppercase tracking-wider text-slate-400">Live data</span>
          </div>
          {breakdown.length === 0 ? (
            <p className="py-12 text-center text-xs text-slate-400">
              Score progression will plot as overs are bowled.
            </p>
          ) : (
            <MeasuredChartBox>
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={breakdown}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1a2740" />
                  <XAxis dataKey="over" stroke="#94a3b8" fontSize={12} label={{ value: "Over", position: "insideBottom", offset: -2, fill: "#94a3b8", fontSize: 10 }} />
                  <YAxis stroke="#94a3b8" fontSize={12} allowDecimals={false} />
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
            </MeasuredChartBox>
          )}
        </Card>
      </div>

      {/* Player stats tables — stacked full-width so SR and Econ never clip on 1280px desktop */}
      <div className="grid grid-cols-1 gap-4">
        <Card className="space-y-3">
          <h3 className="font-display text-base font-bold text-white">
            Batter statistics (Innings {currentInning})
          </h3>
          {!stats || stats.batsmen.length === 0 ? (
            <p className="py-4 text-center text-xs text-slate-400">No batter stats yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[360px] text-left text-xs">
                <thead>
                  <tr className="border-b border-navy-700 uppercase tracking-wider text-slate-400">
                    <th className="py-2 pr-2">Batter</th>
                    <th className="px-1.5 py-2 text-right">R</th>
                    <th className="px-1.5 py-2 text-right">B</th>
                    <th className="px-1.5 py-2 text-right">4s</th>
                    <th className="px-1.5 py-2 text-right">6s</th>
                    <th className="py-2 pl-1.5 text-right">SR</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-navy-700/60">
                  {stats.batsmen.map((b) => (
                    <tr key={b.player_id}>
                      <td className="py-2 pr-2 font-medium text-white">
                        {b.name}
                        {b.is_on_strike && <span className="ml-1 text-pitch-400">*</span>}
                      </td>
                      <td className="px-1.5 py-2 text-right font-semibold text-white">{b.runs}</td>
                      <td className="px-1.5 py-2 text-right text-slate-300">{b.balls}</td>
                      <td className="px-1.5 py-2 text-right text-slate-300">{b.fours}</td>
                      <td className="px-1.5 py-2 text-right text-slate-300">{b.sixes}</td>
                      <td className="py-2 pl-1.5 text-right text-slate-300">{b.strike_rate.toFixed(1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card className="space-y-3">
          <h3 className="font-display text-base font-bold text-white">
            Bowler statistics (Innings {currentInning})
          </h3>
          {!stats || stats.bowlers.length === 0 ? (
            <p className="py-4 text-center text-xs text-slate-400">No bowler stats yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[360px] text-left text-xs">
                <thead>
                  <tr className="border-b border-navy-700 uppercase tracking-wider text-slate-400">
                    <th className="py-2 pr-2">Bowler</th>
                    <th className="px-1.5 py-2 text-right">O</th>
                    <th className="px-1.5 py-2 text-right">M</th>
                    <th className="px-1.5 py-2 text-right">R</th>
                    <th className="px-1.5 py-2 text-right">W</th>
                    <th className="py-2 pl-1.5 text-right">Econ</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-navy-700/60">
                  {stats.bowlers.map((bw) => (
                    <tr key={bw.player_id}>
                      <td className="py-2 pr-2 font-medium text-white">{bw.name}</td>
                      <td className="px-1.5 py-2 text-right text-slate-300">{bw.overs}</td>
                      <td className="px-1.5 py-2 text-right text-slate-300">{bw.maidens}</td>
                      <td className="px-1.5 py-2 text-right text-slate-300">{bw.runs_conceded}</td>
                      <td className="px-1.5 py-2 text-right font-semibold text-white">{bw.wickets}</td>
                      <td className="py-2 pl-1.5 text-right text-slate-300">{bw.economy.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>

      {/* Fall of wickets */}
      {fow.length > 0 && (
        <Card className="space-y-2">
          <h3 className="font-display text-sm font-bold text-white">Fall of wickets</h3>
          <div className="flex flex-wrap gap-2">
            {fow.map((f) => (
              <span
                key={`an-fow-${f.inning}-${f.wicket_number}`}
                className="rounded-md border border-navy-700 bg-navy-900/70 px-2.5 py-1 text-xs text-slate-300"
              >
                <span className="font-semibold text-red-400">{f.wicket_number}-{f.score}</span>{" "}
                {f.batsman_name} ({f.overs} ov)
              </span>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

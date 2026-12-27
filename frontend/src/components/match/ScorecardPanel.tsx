"use client";

import { Card } from "@/components/ui/Card";
import type { MatchDetail } from "@/types/match";

interface ScorecardPanelProps {
  match: MatchDetail;
}

export function ScorecardPanel({ match }: ScorecardPanelProps) {
  const innKey = `inning_${match.current_inning}`;
  const inn = match.scorecard?.innings?.[innKey] ?? null;
  const fow = match.current_inning === 2 ? match.fall_of_wickets.inning_2 : match.fall_of_wickets.inning_1;
  const { striker_id, non_striker_id, current_bowler_id } = match.progress;

  if (!inn) {
    return (
      <Card>
        <h2 className="font-display text-lg font-bold text-white">Scorecard</h2>
        <p className="mt-2 text-sm text-slate-400">Scorecard data is not available yet for this innings.</p>
      </Card>
    );
  }

  return (
    <Card className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-display text-lg font-bold text-white">
            Scorecard — {inn.batting_team_name ?? `Innings ${match.current_inning}`}
          </h2>
          <p className="text-xs text-slate-400">
            Bowling: {inn.bowling_team_name ?? "TBD"}
          </p>
        </div>
        <span className="text-sm font-bold text-pitch-400">
          {inn.total_runs}/{inn.wickets} ({inn.overs} ov)
        </span>
      </div>

      {/* Batters table */}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[440px] text-left text-sm">
          <thead>
            <tr className="border-b border-navy-700 text-xs uppercase tracking-wider text-slate-400">
              <th className="py-2 pr-3 font-medium">Batter</th>
              <th className="px-2 py-2 text-right font-medium">R</th>
              <th className="px-2 py-2 text-right font-medium">B</th>
              <th className="px-2 py-2 text-right font-medium">4s</th>
              <th className="px-2 py-2 text-right font-medium">6s</th>
              <th className="py-2 pl-2 text-right font-medium">SR</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-navy-700/60">
            {inn.batsmen.length === 0 ? (
              <tr>
                <td colSpan={6} className="py-4 text-center text-xs text-slate-400">
                  No batting figures recorded yet.
                </td>
              </tr>
            ) : (
              inn.batsmen.map((b) => {
                const isStriker = b.player_id === striker_id && !b.dismissed;
                const isNonStriker = b.player_id === non_striker_id && !b.dismissed;
                return (
                  <tr key={b.player_id} className={isStriker ? "bg-pitch-500/5" : ""}>
                    <td className="py-2.5 pr-3">
                      <div className="font-medium text-white">
                        {b.name}
                        {isStriker && (
                          <span className="ml-1.5 text-xs font-bold text-pitch-400" title="On strike">
                            *
                          </span>
                        )}
                        {isNonStriker && (
                          <span className="ml-1.5 text-[10px] font-semibold uppercase text-slate-400">
                            batting
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-slate-400">
                        {b.dismissed ? b.dismissal_type ?? "out" : "not out"}
                      </div>
                    </td>
                    <td className="px-2 py-2.5 text-right font-semibold text-white">{b.runs}</td>
                    <td className="px-2 py-2.5 text-right text-slate-300">{b.balls}</td>
                    <td className="px-2 py-2.5 text-right text-slate-300">{b.fours}</td>
                    <td className="px-2 py-2.5 text-right text-slate-300">{b.sixes}</td>
                    <td className="py-2.5 pl-2 text-right text-slate-300">{b.strike_rate.toFixed(1)}</td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {/* Extras line */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-navy-700/70 bg-navy-900/60 px-3.5 py-2 text-xs text-slate-300">
        <span className="font-semibold text-slate-200">Extras: {inn.extras.total}</span>
        <span>
          wd {inn.extras.wides}, nb {inn.extras.no_balls}, b {inn.extras.byes}, lb {inn.extras.leg_byes}
        </span>
      </div>

      {/* Bowlers table */}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[400px] text-left text-sm">
          <thead>
            <tr className="border-b border-navy-700 text-xs uppercase tracking-wider text-slate-400">
              <th className="py-2 pr-3 font-medium">Bowler</th>
              <th className="px-2 py-2 text-right font-medium">O</th>
              <th className="px-2 py-2 text-right font-medium">R</th>
              <th className="px-2 py-2 text-right font-medium">W</th>
              <th className="py-2 pl-2 text-right font-medium">Econ</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-navy-700/60">
            {inn.bowlers.length === 0 ? (
              <tr>
                <td colSpan={5} className="py-4 text-center text-xs text-slate-400">
                  No bowling figures recorded yet.
                </td>
              </tr>
            ) : (
              inn.bowlers.map((bw) => {
                const isCurrent = bw.player_id === current_bowler_id;
                return (
                  <tr key={bw.player_id} className={isCurrent ? "bg-sky-500/5" : ""}>
                    <td className="py-2.5 pr-3 font-medium text-white">
                      {bw.name}
                      {isCurrent && (
                        <span className="ml-1.5 rounded bg-sky-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-sky-300">
                          bowling
                        </span>
                      )}
                    </td>
                    <td className="px-2 py-2.5 text-right text-slate-300">{bw.overs}</td>
                    <td className="px-2 py-2.5 text-right text-slate-300">{bw.runs_given}</td>
                    <td className="px-2 py-2.5 text-right font-semibold text-white">{bw.wickets}</td>
                    <td className="py-2.5 pl-2 text-right text-slate-300">{bw.economy.toFixed(2)}</td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {/* Fall of wickets */}
      {fow && fow.length > 0 && (
        <div className="space-y-1.5 border-t border-navy-700/70 pt-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Fall of wickets
          </h3>
          <div className="flex flex-wrap gap-2">
            {fow.map((f) => (
              <span
                key={`${f.inning}-${f.wicket_number}`}
                className="rounded-md border border-navy-700 bg-navy-900/70 px-2 py-1 text-xs text-slate-300"
              >
                <span className="font-semibold text-red-400">{f.wicket_number}-{f.score}</span>{" "}
                ({f.batsman_name}, {f.overs})
              </span>
            ))}
          </div>
        </div>
      )}
    </Card>
  );
}

import Link from "next/link";
import { ArrowRight, MapPin, Radio } from "lucide-react";

import { Card } from "@/components/ui/Card";
import { cn } from "@/lib/cn";
import { formatMatchState, formatMatchStatus, formatScoreLine, hasScoreData } from "@/lib/formatters";
import type { MatchSummary } from "@/types/api";

interface MatchCardProps {
  match: MatchSummary;
}

function statusBadgeStyle(status: string): string {
  switch (status.toLowerCase()) {
    case "live":
      return "border-pitch-500/50 bg-pitch-500/15 text-pitch-400";
    case "completed":
      return "border-slate-500/40 bg-slate-500/15 text-slate-300";
    case "abandoned":
      return "border-amber-500/40 bg-amber-500/15 text-amber-300";
    default:
      return "border-sky-500/40 bg-sky-500/15 text-sky-300";
  }
}

export function MatchCard({ match }: MatchCardProps) {
  const isLive = match.status.toLowerCase() === "live";
  const teamAName = match.team_a?.name ?? "TBD";
  const teamAShort = match.team_a?.short_name ?? "TBA";
  const teamBName = match.team_b?.name ?? "TBD";
  const teamBShort = match.team_b?.short_name ?? "TBB";
  const matchHref = `/matches/${encodeURIComponent(match.public_id)}`;

  return (
    <Link href={matchHref} className="group block rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pitch-400">
      <Card interactive className="flex h-full flex-col justify-between gap-4">
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <span
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-bold tracking-wider",
                  statusBadgeStyle(match.status)
                )}
              >
                {isLive && <Radio className="h-3 w-3 animate-pulse" aria-hidden="true" />}
                {formatMatchStatus(match.status)}
              </span>
              <span className="rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[10px] font-bold tracking-wider text-amber-300">
                SIMULATED
              </span>
            </div>
            <span className="text-xs font-medium text-slate-400">
              {match.match_type} • {match.overs} overs • ID: {match.public_id}
            </span>
          </div>

          <div className="space-y-2.5">
            <div className="flex items-center justify-between gap-3">
              <div className="flex min-w-0 items-center gap-2.5">
                <span className="flex h-8 w-11 shrink-0 items-center justify-center rounded-md bg-navy-700 text-xs font-bold text-slate-200">
                  {teamAShort}
                </span>
                <span className="truncate font-semibold text-white">{teamAName}</span>
              </div>
            </div>
            <div className="flex items-center justify-between gap-3">
              <div className="flex min-w-0 items-center gap-2.5">
                <span className="flex h-8 w-11 shrink-0 items-center justify-center rounded-md bg-navy-700 text-xs font-bold text-slate-200">
                  {teamBShort}
                </span>
                <span className="truncate font-semibold text-white">{teamBName}</span>
              </div>
            </div>
          </div>

          <div className="rounded-xl border border-navy-700/80 bg-navy-900/70 px-3.5 py-2.5">
            {hasScoreData(match) ? (
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="font-display text-lg font-extrabold text-pitch-400">
                  {formatScoreLine(match)}
                </span>
                <span className="text-xs text-slate-400">
                  {formatMatchState(match.match_state)} • CRR {match.run_rate.toFixed(2)}
                </span>
              </div>
            ) : (
              <p className="text-xs text-slate-400">
                Score will appear once the first ball is bowled.
              </p>
            )}
            {match.target !== null && (
              <p className="mt-1 text-xs font-medium text-sky-300">Target: {match.target}</p>
            )}
            {match.result && (
              <p className="mt-1 text-xs font-medium text-slate-200">{match.result}</p>
            )}
          </div>
        </div>

        <div className="flex items-center justify-between border-t border-navy-700/70 pt-3 text-xs">
          <span className="inline-flex min-w-0 items-center gap-1.5 truncate text-slate-400">
            <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span className="truncate">{match.venue ?? "Venue TBD"}</span>
          </span>
          <span className="inline-flex shrink-0 items-center gap-1 font-semibold text-pitch-400 transition-transform group-hover:translate-x-0.5">
            Open match
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
        </div>
      </Card>
    </Link>
  );
}

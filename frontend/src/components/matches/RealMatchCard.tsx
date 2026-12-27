import Link from "next/link";
import { ArrowRight, Calendar, MapPin, Radio } from "lucide-react";

import { Card } from "@/components/ui/Card";
import { cn } from "@/lib/cn";
import {
  findTeamShortName,
  formatMatchScores,
  formatMatchType,
  formatScheduledDate,
  resolveDisplayStatus,
} from "@/lib/cricketFormat";
import type { LiveMatchItem } from "@/types/live";

interface RealMatchCardProps {
  match: LiveMatchItem;
}

function statusBadge(status: string): { label: string; className: string; live: boolean } {
  switch (status.toLowerCase()) {
    case "live":
      return {
        label: "LIVE",
        className: "border-pitch-500/50 bg-pitch-500/15 text-pitch-400",
        live: true,
      };
    case "completed":
      return {
        label: "COMPLETED",
        className: "border-slate-500/40 bg-slate-500/15 text-slate-300",
        live: false,
      };
    default:
      return {
        label: "UPCOMING",
        className: "border-sky-500/40 bg-sky-500/15 text-sky-300",
        live: false,
      };
  }
}

export function RealMatchCard({ match }: RealMatchCardProps) {
  const displayStatus = resolveDisplayStatus(match);
  const badge = statusBadge(displayStatus);
  const href = `/matches/live/${encodeURIComponent(match.external_id)}`;
  const scheduled = formatScheduledDate(match.start_time_gmt);
  const formattedScores = formatMatchScores(match);
  const matchTypeLabel = formatMatchType(match.match_type);

  return (
    <Link
      href={href}
      className="group block min-w-0 rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pitch-400"
    >
      <Card interactive className="flex h-full min-w-0 flex-col justify-between gap-4">
        <div className="min-w-0 space-y-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <span
                className={cn(
                  "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-bold tracking-wider",
                  badge.className
                )}
              >
                {badge.live && <Radio className="h-3 w-3 animate-pulse" aria-hidden="true" />}
                {badge.label}
              </span>
              <span className="rounded-full border border-sky-500/40 bg-sky-500/10 px-2 py-0.5 text-[10px] font-bold tracking-wider text-sky-300">
                REAL
              </span>
            </div>
            {matchTypeLabel && (
              <span className="rounded-md border border-navy-700 bg-navy-900 px-2 py-0.5 text-[11px] font-semibold tracking-wider text-slate-300">
                {matchTypeLabel}
              </span>
            )}
          </div>

          <p className="line-clamp-2 break-words text-xs font-medium leading-relaxed text-slate-300" title={match.name}>
            {match.name}
          </p>

          {match.teams.length > 0 && (
            <div className="space-y-2">
              {match.teams.slice(0, 2).map((team) => {
                const shortName = findTeamShortName(match, team);
                return (
                  <div key={team} className="flex min-w-0 items-center gap-2.5">
                    <span
                      className="flex h-7 min-w-[3rem] max-w-[6.5rem] shrink-0 items-center justify-center rounded-md bg-navy-700 px-2 text-[11px] font-bold text-slate-200"
                      title={shortName}
                    >
                      <span className="truncate">{shortName}</span>
                    </span>
                    <span className="min-w-0 flex-1 truncate font-semibold text-white" title={team}>
                      {team}
                    </span>
                  </div>
                );
              })}
            </div>
          )}

          {formattedScores.length > 0 ? (
            <div className="space-y-1.5 rounded-xl border border-navy-700/80 bg-navy-900/70 px-3.5 py-2.5">
              {formattedScores.map((inn) => (
                <div
                  key={inn.key}
                  className="flex min-w-0 items-baseline justify-between gap-3 text-xs"
                >
                  <span
                    className="min-w-0 flex-1 truncate text-slate-300"
                    title={inn.rawLabel ?? inn.label}
                  >
                    {inn.label}
                  </span>
                  <span className="shrink-0 whitespace-nowrap font-display text-sm font-bold text-pitch-400">
                    {inn.scoreText}
                    {inn.oversText ? (
                      <span className="ml-1 text-xs font-semibold text-slate-400">
                        ({inn.oversText})
                      </span>
                    ) : null}
                  </span>
                </div>
              ))}
              {displayStatus === "live" &&
                formattedScores.length === 1 &&
                match.teams.length >= 2 && (() => {
                  const battedLower = formattedScores[0]!.teamLabel.trim().toLowerCase();
                  const waitingTeam = match.teams.find(
                    (t) => t.trim().toLowerCase() !== battedLower
                  );
                  return waitingTeam ? (
                    <div className="flex min-w-0 items-baseline justify-between gap-3 text-xs">
                      <span className="min-w-0 flex-1 truncate text-slate-400">{waitingTeam}</span>
                      <span className="shrink-0 text-[11px] font-medium text-slate-400">
                        Yet to bat
                      </span>
                    </div>
                  ) : null;
                })()}
            </div>
          ) : (
            <div className="rounded-xl border border-navy-700/80 bg-navy-900/70 px-3.5 py-2 text-xs text-slate-300">
              {match.status_text ? (
                <p className="break-words">{match.status_text}</p>
              ) : (
                <p className="text-slate-400">
                  {displayStatus === "upcoming" ? "Not started yet." : "Not yet batted."}
                </p>
              )}
            </div>
          )}

          {formattedScores.length > 0 && match.status_text && (
            <p className="break-words text-xs font-medium text-slate-200">{match.status_text}</p>
          )}
        </div>

        <div className="flex flex-wrap items-end justify-between gap-2 border-t border-navy-700/70 pt-3 text-xs text-slate-400">
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            {match.venue && (
              <span className="inline-flex min-w-0 items-center gap-1" title={match.venue}>
                <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span className="truncate">{match.venue}</span>
              </span>
            )}
            {scheduled && (
              <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
                <Calendar className="h-3 w-3 shrink-0" aria-hidden="true" />
                <span className="truncate">{scheduled}</span>
              </span>
            )}
          </div>
          <span className="inline-flex shrink-0 items-center gap-1 font-semibold text-pitch-400 transition-transform group-hover:translate-x-0.5">
            View match
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
        </div>
      </Card>
    </Link>
  );
}

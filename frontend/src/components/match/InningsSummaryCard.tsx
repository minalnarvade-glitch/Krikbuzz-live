"use client";

import { Sparkles } from "lucide-react";

import { Card } from "@/components/ui/Card";
import type { InningsSummaryItem } from "@/types/match";

interface InningsSummaryCardProps {
  summaries: InningsSummaryItem[];
}

export function InningsSummaryCard({ summaries }: InningsSummaryCardProps) {
  if (summaries.length === 0) return null;

  return (
    <Card
      className="space-y-3 border-sky-500/35 bg-sky-950/20"
      data-testid="innings-summary-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-sky-300" aria-hidden="true" />
          <h2 className="font-display text-base font-bold text-white">
            AI Innings Summary (3 Highlights)
          </h2>
        </div>
        <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
          Separate from ball commentary
        </span>
      </div>

      <div className="space-y-3">
        {summaries.map((item) => (
          <div
            key={`${item.match_id}-${item.innings}`}
            className="rounded-xl border border-navy-700 bg-navy-900/60 p-3"
          >
            <div className="mb-2 flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-sky-300">
                Innings {item.innings} Summary
              </span>
              <span
                className={
                  item.source_provider === "gemini"
                    ? "rounded-full border border-pitch-500/40 bg-pitch-500/15 px-2 py-0.5 text-[10px] font-semibold text-pitch-300"
                    : "rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[10px] font-semibold text-amber-200"
                }
              >
                {item.source_provider === "gemini" ? "Gemini AI" : "Verified Fallback"}
              </span>
            </div>
            <ul className="list-disc space-y-1 pl-4 text-xs text-slate-200">
              {item.highlights.slice(0, 3).map((point, idx) => (
                <li key={idx} className="leading-relaxed">
                  {point}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </Card>
  );
}

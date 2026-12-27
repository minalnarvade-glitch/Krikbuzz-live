"use client";

import { Sparkles } from "lucide-react";

import { Card } from "@/components/ui/Card";
import { cn } from "@/lib/cn";
import type { BallEventPayload, CommentaryItem } from "@/types/match";

interface CommentaryPanelProps {
  commentary: CommentaryItem[];
  balls: BallEventPayload[];
}

export function CommentaryPanel({ commentary, balls }: CommentaryPanelProps) {
  const ballBySeq = new Map<number, BallEventPayload>();
  for (const b of balls) {
    ballBySeq.set(b.seq, b);
  }

  // Chronological newest-first for live viewing; backend returns ASC
  const ordered = [...commentary].reverse();

  return (
    <Card className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-pitch-400" aria-hidden="true" />
          <h2 className="font-display text-lg font-bold text-white">AI Commentary</h2>
        </div>
        <span className="text-[11px] text-slate-400">{commentary.length} line(s)</span>
      </div>

      {ordered.length === 0 ? (
        <p className="py-6 text-center text-sm text-slate-400">
          No commentary generated yet. Lines appear asynchronously after each delivery.
        </p>
      ) : (
        <ul className="max-h-[360px] space-y-2.5 overflow-y-auto pr-1" data-testid="commentary-list">
          {ordered.map((item, idx) => {
            const matchedBall = ballBySeq.get(item.sequence_number);
            const isLatest = idx === 0;
            return (
              <li
                key={item.id || item.ball_event_id}
                className={cn(
                  "rounded-xl border px-3.5 py-2.5 text-sm",
                  isLatest
                    ? "border-pitch-500/60 bg-pitch-500/10 text-white"
                    : "border-navy-700/70 bg-navy-900/50 text-slate-200"
                )}
              >
                <div className="mb-1 flex items-center justify-between gap-2 text-[11px] text-slate-400">
                  <span className="font-semibold text-pitch-400">
                    {matchedBall
                      ? `Inn ${item.innings} • ${matchedBall.overs} ov • ${matchedBall.score}`
                      : `Inn ${item.innings} • Ball #${item.sequence_number}`}
                  </span>
                  {isLatest && (
                    <span className="rounded bg-pitch-500/20 px-1.5 py-0.5 text-[10px] font-bold text-pitch-300">
                      LATEST
                    </span>
                  )}
                </div>
                <p className="leading-relaxed">{item.text}</p>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

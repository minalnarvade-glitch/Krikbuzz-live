import type { HTMLAttributes } from "react";

import { cn } from "@/lib/cn";

export interface CardProps extends HTMLAttributes<HTMLDivElement> {
  interactive?: boolean;
}

export function Card({ className, interactive = false, ...props }: CardProps) {
  return (
    <div
      className={cn(
        "rounded-2xl border border-navy-700/80 bg-navy-800/80 p-5 shadow-card backdrop-blur-sm",
        interactive &&
          "transition-all duration-200 hover:-translate-y-0.5 hover:border-pitch-500/50 hover:bg-navy-800",
        className
      )}
      {...props}
    />
  );
}

import type { ReactNode } from "react";
import { AlertCircle, Inbox, Loader2, RefreshCw } from "lucide-react";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";

interface LoadingStateProps {
  message?: string;
}

export function LoadingState({ message = "Loading..." }: LoadingStateProps) {
  return (
    <Card
      role="status"
      aria-live="polite"
      className="flex min-h-[180px] flex-col items-center justify-center gap-3 text-center"
    >
      <Loader2 className="h-7 w-7 animate-spin text-pitch-400" aria-hidden="true" />
      <p className="text-sm font-medium text-slate-300">{message}</p>
    </Card>
  );
}

interface ErrorStateProps {
  title?: string;
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
}

export function ErrorState({
  title = "Something went wrong",
  message,
  onRetry,
  retryLabel = "Try again",
}: ErrorStateProps) {
  return (
    <Card
      role="alert"
      className="flex min-h-[180px] flex-col items-center justify-center gap-3 border-red-500/40 bg-red-950/20 text-center"
    >
      <div className="rounded-full bg-red-500/15 p-3 text-red-400">
        <AlertCircle className="h-6 w-6" aria-hidden="true" />
      </div>
      <div className="space-y-1">
        <h2 className="text-base font-semibold text-white">{title}</h2>
        <p className="max-w-md text-sm text-slate-300">{message}</p>
      </div>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry} className="mt-1">
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          {retryLabel}
        </Button>
      )}
    </Card>
  );
}

interface EmptyStateProps {
  title: string;
  message: string;
  action?: ReactNode;
}

export function EmptyState({ title, message, action }: EmptyStateProps) {
  return (
    <Card className="flex min-h-[200px] flex-col items-center justify-center gap-3 text-center">
      <div className="rounded-full bg-navy-700/80 p-3 text-slate-300">
        <Inbox className="h-6 w-6" aria-hidden="true" />
      </div>
      <div className="space-y-1">
        <h2 className="text-base font-semibold text-white">{title}</h2>
        <p className="max-w-md text-sm text-slate-400">{message}</p>
      </div>
      {action && <div className="mt-2">{action}</div>}
    </Card>
  );
}

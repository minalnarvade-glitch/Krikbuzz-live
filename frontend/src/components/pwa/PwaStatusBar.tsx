"use client";

import { useEffect, useState } from "react";
import { WifiOff } from "lucide-react";

const SNAPSHOT_KEY = "krikbuzz_last_scorecard_snapshot_v1";

export interface CachedScorecardSnapshot {
  key: string;
  title: string;
  scoreText: string;
  statusText: string;
  savedAt: string;
  kind: "real" | "simulated";
}

export function saveScorecardSnapshot(snapshot: CachedScorecardSnapshot): void {
  try {
    if (typeof window === "undefined") return;
    window.localStorage.setItem(SNAPSHOT_KEY, JSON.stringify(snapshot));
  } catch {
    // ignore storage quota errors
  }
}

export function readScorecardSnapshot(): CachedScorecardSnapshot | null {
  try {
    if (typeof window === "undefined") return null;
    const raw = window.localStorage.getItem(SNAPSHOT_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<CachedScorecardSnapshot>;
    if (!parsed || typeof parsed.title !== "string" || typeof parsed.savedAt !== "string") {
      return null;
    }
    return {
      key: typeof parsed.key === "string" ? parsed.key : "snapshot",
      title: parsed.title,
      scoreText: typeof parsed.scoreText === "string" ? parsed.scoreText : "Score unavailable",
      statusText: typeof parsed.statusText === "string" ? parsed.statusText : "",
      savedAt: parsed.savedAt,
      kind: parsed.kind === "simulated" ? "simulated" : "real",
    };
  } catch {
    return null;
  }
}

export function PwaStatusBar() {
  const [isOffline, setIsOffline] = useState(false);
  const [snapshot, setSnapshot] = useState<CachedScorecardSnapshot | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;

    const syncStatus = () => {
      const offline = !window.navigator.onLine;
      setIsOffline(offline);
      if (offline) {
        setSnapshot(readScorecardSnapshot());
      }
    };

    syncStatus();
    window.addEventListener("online", syncStatus);
    window.addEventListener("offline", syncStatus);

    // Safe service worker registration (only when supported and outside test runners)
    if (
      "serviceWorker" in window.navigator &&
      process.env.NODE_ENV === "production"
    ) {
      window.navigator.serviceWorker.register("/sw.js").catch(() => {
        // SW registration failure must never break the app
      });
    }

    return () => {
      window.removeEventListener("online", syncStatus);
      window.removeEventListener("offline", syncStatus);
    };
  }, []);

  if (!isOffline) return null;

  return (
    <div
      role="status"
      data-testid="offline-pwa-banner"
      className="border-b border-amber-500/40 bg-amber-950/80 px-4 py-2 text-xs text-amber-100"
    >
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 font-semibold">
          <WifiOff className="h-3.5 w-3.5 text-amber-300" aria-hidden="true" />
          <span>OFFLINE • Showing cached snapshot (not live)</span>
        </div>
        {snapshot ? (
          <span className="text-[11px] text-amber-200/90">
            Last scorecard: <strong>{snapshot.title}</strong> ({snapshot.scoreText}) • Saved{" "}
            {new Date(snapshot.savedAt).toLocaleString()}
          </span>
        ) : (
          <span className="text-[11px] text-amber-200/80">
            No cached scorecard saved yet. Reconnect to load fresh scores.
          </span>
        )}
      </div>
    </div>
  );
}

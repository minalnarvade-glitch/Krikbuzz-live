"use client";

import { useEffect, useRef } from "react";

import { getApiBaseUrl } from "@/lib/config";
import type {
  RealChatMessageItem,
  RealMatchCommentaryEntry,
  RealVoteSummaryResponse,
} from "@/types/live";

function getRealWsUrl(externalId: string, provider = "cricketdata"): string {
  const explicit = (process.env.NEXT_PUBLIC_WS_BASE_URL ?? "").trim().replace(/\/+$/, "");
  const base = explicit
    ? explicit
    : getApiBaseUrl().replace(/^https:/i, "wss:").replace(/^http:/i, "ws:");
  return `${base}/ws/live?externalId=${encodeURIComponent(externalId)}&provider=${encodeURIComponent(provider)}`;
}

interface UseRealMatchWebSocketOptions {
  externalId: string;
  provider?: string;
  enabled: boolean;
  onChatMessage: (msg: RealChatMessageItem) => void;
  onVoteUpdate: (votes: RealVoteSummaryResponse) => void;
  onCommentaryUpdate?: (entry: RealMatchCommentaryEntry) => void;
  onStatusChange?: (connected: boolean) => void;
}

/**
 * Isolated WebSocket room hook for real CricketData matches (`/ws/live?externalId=...`).
 * Reconnects cleanly with exponential backoff and sends ping keep-alives.
 */
export function useRealMatchWebSocket({
  externalId,
  provider = "cricketdata",
  enabled,
  onChatMessage,
  onVoteUpdate,
  onCommentaryUpdate,
  onStatusChange,
}: UseRealMatchWebSocketOptions): void {
  const chatRef = useRef(onChatMessage);
  const voteRef = useRef(onVoteUpdate);
  const commentaryRef = useRef(onCommentaryUpdate);
  const statusRef = useRef(onStatusChange);

  useEffect(() => {
    chatRef.current = onChatMessage;
    voteRef.current = onVoteUpdate;
    commentaryRef.current = onCommentaryUpdate;
    statusRef.current = onStatusChange;
  }, [onChatMessage, onVoteUpdate, onCommentaryUpdate, onStatusChange]);

  useEffect(() => {
    if (!enabled || !externalId) return;
    let disposed = false;
    let attempt = 0;
    let ws: WebSocket | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;

    const clearTimers = () => {
      if (retryTimer !== null) {
        clearTimeout(retryTimer);
        retryTimer = null;
      }
      if (pingTimer !== null) {
        clearInterval(pingTimer);
        pingTimer = null;
      }
    };

    const connect = () => {
      if (disposed) return;
      try {
        ws = new WebSocket(getRealWsUrl(externalId, provider));
      } catch {
        scheduleRetry();
        return;
      }
      const activeWs = ws;

      activeWs.onopen = () => {
        if (disposed) {
          activeWs.close(1000, "unmounted");
          return;
        }
        attempt = 0;
        statusRef.current?.(true);
        pingTimer = setInterval(() => {
          if (activeWs.readyState === WebSocket.OPEN) {
            try {
              activeWs.send("ping");
            } catch {
              // reconnect handled by onclose
            }
          }
        }, 25000);
      };

      activeWs.onmessage = (event: MessageEvent) => {
        if (disposed || typeof event.data !== "string" || event.data === "pong") return;
        try {
          const parsed = JSON.parse(event.data) as {
            type?: string;
            external_id?: string;
            message?: RealChatMessageItem;
            votes?: RealVoteSummaryResponse;
            entry?: RealMatchCommentaryEntry;
          };
          if (parsed.external_id && parsed.external_id !== externalId) return;
          if (parsed.type === "chat_message" && parsed.message && typeof parsed.message.id === "number") {
            chatRef.current(parsed.message);
          } else if (parsed.type === "vote_update" && parsed.votes) {
            voteRef.current(parsed.votes);
          } else if (parsed.type === "commentary_update" && parsed.entry && typeof parsed.entry.id === "number") {
            commentaryRef.current?.(parsed.entry);
          }
        } catch {
          // ignore malformed frame
        }
      };

      activeWs.onclose = () => {
        clearTimers();
        statusRef.current?.(false);
        if (!disposed) scheduleRetry();
      };
    };

    const scheduleRetry = () => {
      const delay = Math.min(1000 * 2 ** attempt, 15000);
      attempt += 1;
      retryTimer = setTimeout(connect, delay);
    };

    connect();

    return () => {
      disposed = true;
      clearTimers();
      if (ws) {
        try {
          ws.close(1000, "unmounted");
        } catch {
          // ignore
        }
      }
      statusRef.current?.(false);
    };
  }, [externalId, provider, enabled]);
}

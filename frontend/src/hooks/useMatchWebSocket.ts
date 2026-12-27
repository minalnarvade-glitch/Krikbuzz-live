"use client";

import { useEffect, useRef } from "react";

import { getWsUrl } from "@/lib/config";
import { useMatchStore } from "@/store/matchStore";
import type { BallEventPayload, MatchWsEvent } from "@/types/match";

export interface UseMatchWebSocketOptions {
  matchRef: string;
  enabled: boolean;
  /** Invoked after a live `ball` event so dependent REST panels (scorecard/stats/predictions) refresh. */
  onBallEvent?: (ball: BallEventPayload) => void;
  /** Invoked on `analytics_update` so full REST analytics can stay synced when needed. */
  onAnalyticsEvent?: () => void;
}

const INITIAL_RETRY_MS = 1000;
const MAX_RETRY_MS = 15000;
const PING_INTERVAL_MS = 25000;

/**
 * Single match-level WebSocket hook connecting to `/ws?matchId=<id>&since=<seq>`.
 * - Guarantees at most one active socket per mounted Match Centre.
 * - Tracks the authoritative ball sequence number in a ref (never mixed with commentary seq).
 * - Automatically reconnects with exponential backoff starting from the latest received ball seq.
 * - Handles `ball`, `commentary`, `chat_message`, `leaderboard_update`, and `analytics_update`.
 */
export function useMatchWebSocket({
  matchRef,
  enabled,
  onBallEvent,
  onAnalyticsEvent,
}: UseMatchWebSocketOptions): void {
  const socketRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pingTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const attemptRef = useRef(0);
  const disposedRef = useRef(false);
  const onBallRef = useRef(onBallEvent);
  const onAnalyticsRef = useRef(onAnalyticsEvent);

  // Keep latest callbacks without tearing down the WebSocket on re-render
  useEffect(() => {
    onBallRef.current = onBallEvent;
  }, [onBallEvent]);

  useEffect(() => {
    onAnalyticsRef.current = onAnalyticsEvent;
  }, [onAnalyticsEvent]);

  useEffect(() => {
    if (!enabled || !matchRef) {
      return;
    }

    disposedRef.current = false;
    attemptRef.current = 0;

    const store = useMatchStore.getState();

    const clearTimers = () => {
      if (reconnectTimerRef.current !== null) {
        clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }
      if (pingTimerRef.current !== null) {
        clearInterval(pingTimerRef.current);
        pingTimerRef.current = null;
      }
    };

    const connect = () => {
      if (disposedRef.current) {
        return;
      }

      // Close any stale socket before opening a new one
      if (socketRef.current) {
        try {
          socketRef.current.close(1000, "reconnecting");
        } catch {
          // ignore close errors
        }
        socketRef.current = null;
      }

      const currentSeq = useMatchStore.getState().lastBallSeq;
      store.setConnectionState(attemptRef.current === 0 ? "CONNECTING" : "RECONNECTING");

      let ws: WebSocket;
      try {
        ws = new WebSocket(getWsUrl(matchRef, currentSeq));
      } catch {
        scheduleReconnect();
        return;
      }
      socketRef.current = ws;

      ws.onopen = () => {
        if (disposedRef.current || socketRef.current !== ws) {
          ws.close(1000, "unmounted");
          return;
        }
        attemptRef.current = 0;
        useMatchStore.getState().setConnectionState("LIVE");

        if (pingTimerRef.current !== null) {
          clearInterval(pingTimerRef.current);
        }
        pingTimerRef.current = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            try {
              ws.send("ping");
            } catch {
              // socket error/close handler will trigger reconnect
            }
          }
        }, PING_INTERVAL_MS);
      };

      ws.onmessage = (event: MessageEvent) => {
        if (disposedRef.current || typeof event.data !== "string") {
          return;
        }
        if (event.data === "pong") {
          return;
        }

        let parsed: MatchWsEvent;
        try {
          parsed = JSON.parse(event.data) as MatchWsEvent;
        } catch {
          return;
        }

        if (!parsed || typeof parsed !== "object" || !("type" in parsed)) {
          return;
        }

        const s = useMatchStore.getState();
        switch (parsed.type) {
          case "ball": {
            if (typeof parsed.seq !== "number" || !Number.isFinite(parsed.seq)) {
              return;
            }
            const prevSeq = s.lastBallSeq;
            s.mergeBalls([parsed]);
            if (parsed.seq > prevSeq) {
              onBallRef.current?.(parsed);
            }
            break;
          }
          case "commentary": {
            if (parsed.commentary && typeof parsed.commentary.ball_event_id === "number") {
              s.mergeCommentary([parsed.commentary]);
            }
            break;
          }
          case "chat_message": {
            if (parsed.message && typeof parsed.message.id === "number") {
              s.addChatMessage(parsed.message);
            }
            break;
          }
          case "leaderboard_update": {
            if (Array.isArray(parsed.leaderboard)) {
              s.setLeaderboard(parsed.leaderboard);
            }
            break;
          }
          case "analytics_update": {
            if (parsed.summary && parsed.win_probability) {
              s.applyAnalyticsUpdate(parsed.summary, parsed.win_probability);
              onAnalyticsRef.current?.();
            }
            break;
          }
          case "innings_summary": {
            if (parsed.summary && typeof parsed.summary.innings === "number") {
              s.mergeInningsSummaries([parsed.summary]);
            }
            break;
          }
          default:
            break;
        }
      };

      ws.onerror = () => {
        // onclose will always follow and schedule reconnect
      };

      ws.onclose = () => {
        if (pingTimerRef.current !== null) {
          clearInterval(pingTimerRef.current);
          pingTimerRef.current = null;
        }
        if (socketRef.current === ws) {
          socketRef.current = null;
        }
        if (disposedRef.current) {
          useMatchStore.getState().setConnectionState("DISCONNECTED");
          return;
        }
        scheduleReconnect();
      };
    };

    const scheduleReconnect = () => {
      if (disposedRef.current) {
        return;
      }
      const delay = Math.min(INITIAL_RETRY_MS * 2 ** attemptRef.current, MAX_RETRY_MS);
      attemptRef.current += 1;
      useMatchStore.getState().setConnectionState("RECONNECTING");
      if (reconnectTimerRef.current !== null) {
        clearTimeout(reconnectTimerRef.current);
      }
      reconnectTimerRef.current = setTimeout(() => {
        reconnectTimerRef.current = null;
        connect();
      }, delay);
    };

    connect();

    return () => {
      disposedRef.current = true;
      clearTimers();
      if (socketRef.current) {
        try {
          socketRef.current.close(1000, "component unmount");
        } catch {
          // ignore
        }
        socketRef.current = null;
      }
      useMatchStore.getState().setConnectionState("DISCONNECTED");
    };
  }, [matchRef, enabled]);
}

import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useMatchWebSocket } from "@/hooks/useMatchWebSocket";
import { useMatchStore } from "@/store/matchStore";
import type { BallEventPayload } from "@/types/match";

class MockWebSocket {
  static instances: MockWebSocket[] = [];
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSING = 2;
  static readonly CLOSED = 3;

  readonly url: string;
  readyState = MockWebSocket.CONNECTING;
  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;
  closedWith: { code?: number; reason?: string } | null = null;
  sent: string[] = [];

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  send(data: string) {
    this.sent.push(data);
  }

  close(code?: number, reason?: string) {
    this.readyState = MockWebSocket.CLOSED;
    this.closedWith = { code, reason };
    this.onclose?.({ code: code ?? 1000 } as CloseEvent);
  }

  triggerOpen() {
    this.readyState = MockWebSocket.OPEN;
    this.onopen?.(new Event("open"));
  }

  triggerMessage(data: unknown) {
    this.onmessage?.({
      data: typeof data === "string" ? data : JSON.stringify(data),
    } as MessageEvent);
  }

  triggerDrop() {
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.({ code: 1006 } as CloseEvent);
  }
}

function makeBall(seq: number, runs = 4): BallEventPayload {
  return {
    type: "ball",
    seq,
    event_id: `ev-${seq}`,
    match_id: 1,
    innings: 1,
    over: 0,
    ball: seq,
    runs,
    extra_runs: 0,
    total_runs: runs,
    is_legal: true,
    is_free_hit: false,
    is_wicket: false,
    dismissal_type: null,
    dismissed_player_id: null,
    extras: { type: "none", wide: false, no_ball: false, bye: false, leg_bye: false, extra_runs: 0 },
    wickets: 0,
    score: `${runs}/0`,
    overs: `0.${seq}`,
    batsman_id: 1,
    batsman_name: "Batter A",
    non_striker_id: 2,
    non_striker_name: "Batter B",
    bowler_id: 9,
    bowler_name: "Bowler X",
    timestamp: "2026-12-26T10:00:00Z",
  };
}

beforeEach(() => {
  vi.useFakeTimers();
  MockWebSocket.instances = [];
  vi.stubGlobal("WebSocket", MockWebSocket);
  useMatchStore.getState().resetForMatch("demo");
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("useMatchWebSocket", () => {
  it("connects with latest ball seq, handles all 5 WS event types, deduplicates, and cleans up", () => {
    useMatchStore.getState().mergeBalls([makeBall(1, 1), makeBall(2, 2)]);
    const onBall = vi.fn();

    const { unmount, rerender } = renderHook(
      ({ matchRef }) => useMatchWebSocket({ matchRef, enabled: true, onBallEvent: onBall }),
      { initialProps: { matchRef: "demo" } }
    );

    // Re-render must NOT create a second socket
    rerender({ matchRef: "demo" });
    expect(MockWebSocket.instances).toHaveLength(1);
    const ws = MockWebSocket.instances[0]!;
    expect(ws.url).toContain("/ws?matchId=demo&since=2");

    act(() => ws.triggerOpen());
    expect(useMatchStore.getState().connectionState).toBe("LIVE");

    // Out-of-order + duplicate ball delivery
    act(() => {
      ws.triggerMessage(makeBall(4, 6));
      ws.triggerMessage(makeBall(3, 4));
      ws.triggerMessage(makeBall(3, 4)); // duplicate ignored
    });
    expect(useMatchStore.getState().balls.map((b) => b.seq)).toEqual([1, 2, 3, 4]);
    expect(useMatchStore.getState().lastBallSeq).toBe(4);
    expect(onBall).toHaveBeenCalledTimes(1); // seq 4 > prev 2; seq 3 <= 4 ignored

    // Commentary event (uses ball_event_id, separate from ball seq)
    act(() => {
      ws.triggerMessage({
        type: "commentary",
        commentary: {
          id: 50,
          ball_event_id: 100,
          sequence_number: 4,
          innings: 1,
          text: "Massive six over mid-wicket!",
          created_at: "2026-12-26T10:00:01Z",
        },
      });
    });
    expect(useMatchStore.getState().commentary).toHaveLength(1);
    expect(useMatchStore.getState().lastBallSeq).toBe(4);

    // Chat message event + duplicate ignored
    act(() => {
      ws.triggerMessage({
        type: "chat_message",
        message: { id: 7, user_name: "Fan One", name: "Fan One", text: "What a shot!", created_at: "2026-12-26T10:00:02Z" },
      });
      ws.triggerMessage({
        type: "chat_message",
        message: { id: 7, user_name: "Fan One", name: "Fan One", text: "What a shot!", created_at: "2026-12-26T10:00:02Z" },
      });
    });
    expect(useMatchStore.getState().chatMessages).toHaveLength(1);

    // Leaderboard update event
    act(() => {
      ws.triggerMessage({
        type: "leaderboard_update",
        match_id: 1,
        innings: 1,
        over: 0,
        leaderboard: [{ rank: 1, name: "Fan One", points: 10, correct: 1, adjacent: 0, total_predictions: 1 }],
      });
    });
    expect(useMatchStore.getState().leaderboard[0]?.points).toBe(10);

    // Analytics update event
    act(() => {
      ws.triggerMessage({
        type: "analytics_update",
        match_id: 1,
        innings: 1,
        summary: {
          total_runs: 13,
          wickets: 0,
          overs: "0.4",
          current_run_rate: 19.5,
          required_run_rate: null,
          boundaries: { fours: 1, sixes: 1, total: 2 },
          extras: { total: 0, wides: 0, no_balls: 0, byes: 0, leg_byes: 0 },
        },
        win_probability: {
          match_id: 1,
          public_id: "demo",
          team_a_id: 1,
          team_a_name: "Team A",
          team_b_id: 2,
          team_b_name: "Team B",
          method: "heuristic",
          is_estimate: true,
          available: false,
          team_a_probability: null,
          team_b_probability: null,
          reason: "first_innings_no_target",
        },
      });
    });
    expect(useMatchStore.getState().liveAnalyticsSummary?.total_runs).toBe(13);

    // Malformed frame does not crash
    act(() => ws.triggerMessage("not-json"));

    unmount();
    expect(ws.closedWith).not.toBeNull();
    expect(useMatchStore.getState().connectionState).toBe("DISCONNECTED");
  });

  it("reconnects automatically with exponential backoff using updated lastBallSeq", () => {
    renderHook(() => useMatchWebSocket({ matchRef: "demo", enabled: true }));
    expect(MockWebSocket.instances).toHaveLength(1);
    const ws1 = MockWebSocket.instances[0]!;

    act(() => {
      ws1.triggerOpen();
      ws1.triggerMessage(makeBall(5, 1));
      ws1.triggerDrop();
    });

    expect(useMatchStore.getState().connectionState).toBe("RECONNECTING");

    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(MockWebSocket.instances).toHaveLength(2);
    expect(MockWebSocket.instances[1]!.url).toContain("/ws?matchId=demo&since=5");

    // Second drop backs off to 2000ms
    act(() => {
      MockWebSocket.instances[1]!.triggerDrop();
      vi.advanceTimersByTime(1500);
    });
    expect(MockWebSocket.instances).toHaveLength(2);
    act(() => {
      vi.advanceTimersByTime(500);
    });
    expect(MockWebSocket.instances).toHaveLength(3);
  });
});

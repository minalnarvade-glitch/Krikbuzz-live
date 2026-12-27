import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AskMatchPanel } from "@/components/match/AskMatchPanel";
import { InningsSummaryCard } from "@/components/match/InningsSummaryCard";
import { PwaStatusBar, saveScorecardSnapshot } from "@/components/pwa/PwaStatusBar";
import { useWicketNotifications } from "@/hooks/useWicketNotifications";
import { matchCentreService } from "@/services/matchCentreService";
import { useAuthStore } from "@/store/authStore";
import { useMatchStore } from "@/store/matchStore";
import type { BallEventPayload } from "@/types/match";

function makeBall(overrides: Partial<BallEventPayload> = {}): BallEventPayload {
  return {
    type: "ball",
    seq: 1,
    event_id: "evt-1",
    match_id: 42,
    innings: 1,
    over: 0,
    ball: 1,
    runs: 0,
    extra_runs: 0,
    total_runs: 0,
    is_legal: true,
    is_free_hit: false,
    is_wicket: false,
    dismissal_type: null,
    dismissed_player_id: null,
    extras: { type: "none", wide: false, no_ball: false, bye: false, leg_bye: false, extra_runs: 0 },
    wickets: 0,
    score: "0/0",
    overs: "0.1",
    batsman_id: 1,
    batsman_name: "A. Batter",
    non_striker_id: 2,
    non_striker_name: "B. Partner",
    bowler_id: 3,
    bowler_name: "C. Bowler",
    timestamp: "2026-12-27T08:00:00Z",
    ...overrides,
  };
}

describe("G2 Innings Summary & Bonus A/B/C features", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    useMatchStore.getState().resetForMatch("test");
    useAuthStore.setState({ user: null, token: null });
    delete (window as unknown as Record<string, unknown>).SpeechRecognition;
    delete (window as unknown as Record<string, unknown>).webkitSpeechRecognition;
  });

  it("renders exactly 3 innings highlights labeled as separate from ball commentary", () => {
    render(
      <InningsSummaryCard
        summaries={[
          {
            id: 1,
            match_id: 42,
            innings: 1,
            highlights: [
              "Team A finished innings 1 on 14/0 in 1.0 overs.",
              "Top scorer: A. Batter with 10 runs off 4 balls.",
              "Target set for innings 2: 15 runs.",
            ],
            source_provider: "fallback",
            status: "completed",
            created_at: "2026-12-27T08:00:00Z",
          },
        ]}
      />
    );

    expect(screen.getByTestId("innings-summary-card")).toBeInTheDocument();
    expect(screen.getByText(/Separate from ball commentary/i)).toBeInTheDocument();
    expect(screen.getByText(/Verified Fallback/i)).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
  });

  it("shows offline PWA banner with last cached scorecard snapshot and never claims live", () => {
    saveScorecardSnapshot({
      key: "live-abc",
      title: "Australia vs New Zealand",
      scoreText: "245/4 (60.2 ov)",
      statusText: "Day 1",
      savedAt: "2026-12-27T07:30:00Z",
      kind: "real",
    });
    const onlineSpy = vi.spyOn(window.navigator, "onLine", "get").mockReturnValue(false);

    render(<PwaStatusBar />);

    expect(screen.getByTestId("offline-pwa-banner")).toBeInTheDocument();
    expect(screen.getByText(/OFFLINE • Showing cached snapshot \(not live\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Australia vs New Zealand/i)).toBeInTheDocument();
    expect(screen.getByText(/245\/4/i)).toBeInTheDocument();
    onlineSpy.mockRestore();
  });

  it("deduplicates opt-in wicket browser notifications and respects permission", async () => {
    const notifyCalls: Array<{ title: string; options?: NotificationOptions }> = [];
    class FakeNotification {
      static permission: NotificationPermission = "granted";
      static requestPermission = vi.fn(async () => "granted" as NotificationPermission);
      constructor(title: string, options?: NotificationOptions) {
        notifyCalls.push({ title, options });
      }
    }
    Object.defineProperty(window, "Notification", {
      value: FakeNotification,
      configurable: true,
    });
    window.localStorage.setItem("krikbuzz_wicket_notifications_enabled_v1", "true");

    function Harness({ balls }: { balls: BallEventPayload[] }) {
      const state = useWicketNotifications("IND vs AUS", balls);
      return <span data-testid="alert-state">{state.enabled ? "on" : "off"}</span>;
    }

    const initialWicket = makeBall({ seq: 1, is_wicket: true, dismissal_type: "bowled" });
    const { rerender } = render(<Harness balls={[initialWicket]} />);
    // Initial historical wicket is primed and must NOT notify
    expect(notifyCalls).toHaveLength(0);

    const liveWicket = makeBall({ seq: 2, is_wicket: true, dismissal_type: "caught", score: "12/2" });
    await act(async () => {
      rerender(<Harness balls={[initialWicket, liveWicket]} />);
    });
    expect(notifyCalls).toHaveLength(1);
    expect(notifyCalls[0]!.title).toContain("WICKET!");

    // Re-rendering with the exact same wicket seq must NOT duplicate notification
    await act(async () => {
      rerender(<Harness balls={[initialWicket, liveWicket]} />);
    });
    expect(notifyCalls).toHaveLength(1);
  });

  it("supports Voice Ask the Match when SpeechRecognition exists and degrades gracefully when unsupported", async () => {
    useAuthStore.setState({
      token: "jwt-token",
      user: { id: 1, name: "Fan", email: "fan@example.com", role: "fan" },
    });

    // 1. Unsupported browser fallback
    const { unmount } = render(<AskMatchPanel matchRef="demo" />);
    expect(screen.getByTestId("voice-ask-unsupported")).toBeInTheDocument();
    expect(screen.getByTestId("voice-ask-button")).toBeInTheDocument();
    unmount();

    // 2. Supported browser converts speech transcript and calls existing askMatch API
    const askSpy = vi.spyOn(matchCentreService, "askMatch").mockResolvedValue({
      answer: "Current score is 14/0 in 1.0 overs.",
      sources: { grounded: true },
    });
    class FakeSpeechRecognition {
      lang = "en-US";
      interimResults = false;
      maxAlternatives = 1;
      onresult: ((ev: { results: Array<Array<{ transcript: string }>> }) => void) | null = null;
      onerror: (() => void) | null = null;
      onend: (() => void) | null = null;
      start() {
        this.onresult?.({ results: [[{ transcript: "What is the current score?" }]] });
      }
      stop() {
        this.onend?.();
      }
    }
    (window as unknown as Record<string, unknown>).SpeechRecognition = FakeSpeechRecognition;

    render(<AskMatchPanel matchRef="demo" />);
    expect(screen.queryByTestId("voice-ask-unsupported")).not.toBeInTheDocument();

    await act(async () => {
      fireEvent.click(screen.getByTestId("voice-ask-button"));
    });

    expect(askSpy).toHaveBeenCalledWith("demo", "What is the current score?", "jwt-token");
    expect(await screen.findByText(/Current score is 14\/0 in 1.0 overs\./i)).toBeInTheDocument();
  });
});

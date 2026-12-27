import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { AnalyticsPanel } from "@/components/match/AnalyticsPanel";
import { AskMatchPanel } from "@/components/match/AskMatchPanel";
import { BallFeedPanel } from "@/components/match/BallFeedPanel";
import { ChatPanel } from "@/components/match/ChatPanel";
import { CommentaryPanel } from "@/components/match/CommentaryPanel";
import { MatchCentreView } from "@/components/match/MatchCentreView";
import { MatchHeader } from "@/components/match/MatchHeader";
import { PredictionsPanel } from "@/components/match/PredictionsPanel";
import { ScorecardPanel } from "@/components/match/ScorecardPanel";
import { WinProbabilityCard } from "@/components/match/WinProbabilityCard";
import { useAuthStore } from "@/store/authStore";
import { useMatchStore } from "@/store/matchStore";
import type { BallEventPayload, MatchDetail, PredictionStatusResponse } from "@/types/match";

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

class MockResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

beforeAll(() => {
  vi.stubGlobal("ResizeObserver", MockResizeObserver);
});

const SAMPLE_MATCH: MatchDetail = {
  id: 1,
  slug: "demo",
  public_id: "demo",
  team_a: { id: 1, name: "Mumbai Strikers", short_name: "MS", city: "Mumbai" },
  team_b: { id: 2, name: "Bengaluru Blazers", short_name: "BB", city: "Bengaluru" },
  batting_team: { id: 1, name: "Mumbai Strikers", short_name: "MS", city: "Mumbai" },
  bowling_team: { id: 2, name: "Bengaluru Blazers", short_name: "BB", city: "Bengaluru" },
  overs: 20,
  match_type: "T20",
  venue: "Wankhede Stadium",
  status: "live",
  match_state: "innings_2",
  current_inning: 2,
  runs: 48,
  wickets: 2,
  current_overs: "5.3",
  legal_balls: 33,
  run_rate: 8.73,
  target: 165,
  result: null,
  scorecard: {
    match_id: 1,
    innings: {
      inning_2: {
        batting_team_id: 1,
        batting_team_name: "Mumbai Strikers",
        bowling_team_id: 2,
        bowling_team_name: "Bengaluru Blazers",
        total_runs: 48,
        wickets: 2,
        overs: "5.3",
        legal_balls: 33,
        current_run_rate: 8.73,
        required_run_rate: 8.07,
        target: 165,
        runs_needed: 117,
        extras: { total: 4, wides: 2, no_balls: 1, byes: 1, leg_byes: 0 },
        batsmen: [
          {
            player_id: 1,
            name: "Rohit Verma",
            runs: 31,
            balls: 19,
            fours: 4,
            sixes: 1,
            strike_rate: 163.16,
            dismissed: false,
            dismissal_type: null,
          },
        ],
        bowlers: [
          {
            player_id: 9,
            name: "Karan Patel",
            overs: "2.3",
            balls: 15,
            runs_given: 22,
            wickets: 1,
            wides: 1,
            no_balls: 0,
            economy: 8.8,
          },
        ],
      },
    },
  },
  progress: {
    current_over: 5,
    current_ball: 3,
    striker_id: 1,
    non_striker_id: 2,
    current_bowler_id: 9,
    striker_name: "Rohit Verma",
    non_striker_name: "Aarav Shah",
    bowler_name: "Karan Patel",
    batting_team_id: 1,
    bowling_team_id: 2,
    innings_completed: false,
  },
  fall_of_wickets: {
    inning_1: [],
    inning_2: [{ wicket_number: 1, score: 15, overs: "1.4", inning: 2, batsman_id: 3, batsman_name: "Dev Rao" }],
  },
};

const SAMPLE_BALL: BallEventPayload = {
  type: "ball",
  seq: 1,
  event_id: "b-1",
  match_id: 1,
  innings: 2,
  over: 5,
  ball: 3,
  runs: 6,
  extra_runs: 0,
  total_runs: 6,
  is_legal: true,
  is_free_hit: false,
  is_wicket: false,
  dismissal_type: null,
  dismissed_player_id: null,
  extras: { type: "none", wide: false, no_ball: false, bye: false, leg_bye: false, extra_runs: 0 },
  wickets: 2,
  score: "48/2",
  overs: "5.3",
  batsman_id: 1,
  batsman_name: "Rohit Verma",
  non_striker_id: 2,
  non_striker_name: "Aarav Shah",
  bowler_id: 9,
  bowler_name: "Karan Patel",
  timestamp: "2026-12-26T10:00:00Z",
};

beforeEach(() => {
  useAuthStore
    .getState()
    .setAuth("fan-jwt", { id: 10, name: "Fan User", email: "fan@example.com", role: "fan" });
  useMatchStore.getState().resetForMatch("demo");
});

describe("Match Header, Scorecard, Ball Feed & Admin Simulator", () => {
  it("renders scorecard, ball feed, and hides simulator button from fan", () => {
    render(
      <>
        <MatchHeader match={SAMPLE_MATCH} connectionState="LIVE" liveSummary={null} />
        <ScorecardPanel match={SAMPLE_MATCH} />
        <BallFeedPanel balls={[SAMPLE_BALL]} />
      </>
    );

    expect(screen.getByTestId("live-score")).toHaveTextContent("48/2");
    expect(screen.getByTestId("ws-status-badge")).toHaveTextContent("LIVE");
    expect(screen.queryByRole("button", { name: /start simulator/i })).not.toBeInTheDocument();
    expect(screen.getAllByText("Rohit Verma").length).toBeGreaterThan(0);
    expect(screen.getByText("Karan Patel")).toBeInTheDocument();
    expect(screen.getByTestId("ball-feed-list")).toHaveTextContent("6");
  });

  it("shows simulator button for admin and invokes POST /simulate", async () => {
    useAuthStore
      .getState()
      .setAuth("admin-jwt", { id: 1, name: "Admin", email: "admin@example.com", role: "admin" });
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse({ status: "already_running", match_id: 1, public_id: "demo" }, 200));

    const user = userEvent.setup();
    render(<MatchHeader match={SAMPLE_MATCH} connectionState="LIVE" liveSummary={null} />);

    await user.click(screen.getByRole("button", { name: /start simulator/i }));
    expect(await screen.findByTestId("simulator-status")).toHaveTextContent("Already running");
    expect(String(fetchSpy.mock.calls[0]?.[0])).toMatch(/\/api\/matches\/demo\/simulate$/);
  });

  it("shows error state with retry when initial match load fails", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("offline"));
    render(<MatchCentreView matchRef="demo" />);

    expect(await screen.findByRole("alert")).toHaveTextContent(/unable to reach the server/i);
    expect(screen.getByRole("button", { name: /try again/i })).toBeInTheDocument();
  });
});

describe("Predictions & Leaderboard", () => {
  const openStatus: PredictionStatusResponse = {
    match_id: 1,
    public_id: "demo",
    innings: 2,
    over: 6,
    status: "OPEN",
    is_open: true,
    over_started: false,
    over_completed: false,
    scored: false,
    legal_balls: 0,
    recorded_balls: 0,
    actual_runs: null,
    actual_bucket: null,
    user_prediction: null,
  };

  it("submits prediction and displays duplicate 409 error cleanly", async () => {
    const refreshMock = vi.fn().mockResolvedValue(undefined);
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse({ id: 5, match_id: 1, public_id: "demo", innings: 2, over: 6, bucket: "6-10", status: "pending" }, 201)
      )
      .mockResolvedValueOnce(jsonResponse({ detail: "You have already submitted a prediction for this innings and over." }, 409));

    const user = userEvent.setup();
    render(
      <PredictionsPanel
        matchRef="demo"
        innings={2}
        targetOver={6}
        status={openStatus}
        leaderboard={[{ rank: 1, name: "Top Fan", points: 20, correct: 2, adjacent: 0, total_predictions: 2 }]}
        onRefreshStatus={refreshMock}
      />
    );

    expect(screen.getByTestId("leaderboard-list")).toHaveTextContent("Top Fan");
    await user.click(screen.getByRole("button", { name: "6-10" }));
    await user.click(screen.getByRole("button", { name: /submit prediction/i }));
    await waitFor(() => expect(refreshMock).toHaveBeenCalledTimes(1));

    // Trigger duplicate 409
    await user.click(screen.getByRole("button", { name: /submit prediction/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/already submitted/i);
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });

  it("disables controls when backend reports LOCKED", () => {
    render(
      <PredictionsPanel
        matchRef="demo"
        innings={2}
        targetOver={6}
        status={{ ...openStatus, status: "LOCKED", is_open: false, over_started: true }}
        leaderboard={[]}
        onRefreshStatus={vi.fn()}
      />
    );
    expect(screen.getByTestId("prediction-status-badge")).toHaveTextContent("LOCKED");
    expect(screen.getByRole("button", { name: "0-5" })).toBeDisabled();
    expect(screen.getByRole("button", { name: /predictions locked/i })).toBeDisabled();
  });
});

describe("Fan Chat", () => {
  it("sends accepted message, handles 422 moderation and 429 rate limit", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse({ id: 101, user_name: "Fan User", name: "Fan User", text: "What a six!", created_at: "2026-12-26T10:00:00Z" }, 201)
      )
      .mockResolvedValueOnce(jsonResponse({ detail: "Message rejected by moderation (harassment): abusive text" }, 422))
      .mockResolvedValueOnce(jsonResponse({ detail: "Rate limit exceeded. Maximum 5 messages per 10 seconds." }, 429));

    const user = userEvent.setup();
    render(<ChatPanel matchRef="demo" messages={[]} hasMore={false} nextBefore={null} />);

    const input = screen.getByLabelText("Chat message");
    await user.type(input, "What a six!");
    await user.click(screen.getByRole("button", { name: /send/i }));
    await waitFor(() => expect(useMatchStore.getState().chatMessages).toHaveLength(1));

    await user.type(input, "bad text");
    await user.click(screen.getByRole("button", { name: /send/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/moderation/i);

    await user.type(input, "spam");
    await user.click(screen.getByRole("button", { name: /send/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/rate limit/i);
  });
});

describe("AI Commentary, Ask the Match, Analytics & Win Probability", () => {
  it("renders commentary linked to ball seq and empty state", () => {
    const { rerender } = render(<CommentaryPanel commentary={[]} balls={[SAMPLE_BALL]} />);
    expect(screen.getByText(/no commentary generated yet/i)).toBeInTheDocument();

    rerender(
      <CommentaryPanel
        commentary={[{ id: 1, ball_event_id: 99, sequence_number: 1, innings: 2, text: "Launched for six!", created_at: null }]}
        balls={[SAMPLE_BALL]}
      />
    );
    expect(screen.getByTestId("commentary-list")).toHaveTextContent("Launched for six!");
    expect(screen.getByText("LATEST")).toBeInTheDocument();
  });

  it("handles Ask Match grounded answers and errors", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse({ answer: "Mumbai Strikers are 48/2 after 5.3 overs.", sources: { grounded: true } }, 200))
      .mockResolvedValueOnce(jsonResponse({ detail: "Question cannot be empty." }, 422));

    const user = userEvent.setup();
    render(<AskMatchPanel matchRef="demo" />);

    await user.click(screen.getByRole("button", { name: "What is the current score?" }));
    expect(await screen.findByText(/48\/2 after 5\.3 overs/i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/ask the match question/i), "Test error");
    await user.click(screen.getByRole("button", { name: /^ask$/i }));
    expect(await screen.findByText(/Question cannot be empty/i)).toBeInTheDocument();
  });

  it("renders analytics stats tables and win probability available/unavailable states", () => {
    render(
      <>
        <AnalyticsPanel
          currentInning={2}
          liveSummary={null}
          analytics={{
            match_id: 1,
            public_id: "demo",
            overs_per_innings: 20,
            current_inning: 2,
            status: "live",
            innings: {
              inning_2: {
                batting_team_name: "Mumbai Strikers",
                total_runs: 48,
                wickets: 2,
                legal_balls: 33,
                overs: "5.3",
                current_run_rate: 8.73,
                required_run_rate: 8.07,
                powerplay: { overs_limit: 6, runs: 48, wickets: 2, legal_balls: 33, run_rate: 8.73 },
                boundaries: { fours: 4, sixes: 1, total: 5 },
                extras: { total: 4, wides: 2, no_balls: 1, byes: 1, leg_byes: 0 },
                overs_breakdown: [
                  { over: 1, over_number: 0, runs: 10, wickets: 0, legal_balls: 6, cumulative_runs: 10, run_rate: 10, fours: 1, sixes: 0 },
                ],
                fall_of_wickets: [],
              },
            },
          }}
          playerStats={{
            match_id: 1,
            public_id: "demo",
            innings: {
              inning_2: {
                batsmen: [{ player_id: 1, name: "Rohit Verma", runs: 31, balls: 19, fours: 4, sixes: 1, strike_rate: 163.16, dismissed: false, dismissal_type: null, is_on_strike: true }],
                bowlers: [{ player_id: 9, name: "Karan Patel", legal_balls: 15, overs: "2.3", runs_conceded: 22, wickets: 1, economy: 8.8, maidens: 0, wides: 1, no_balls: 0 }],
              },
            },
          }}
        />
        <WinProbabilityCard
          data={{
            match_id: 1,
            public_id: "demo",
            team_a_id: 1,
            team_a_name: "Mumbai Strikers",
            team_b_id: 2,
            team_b_name: "Bengaluru Blazers",
            method: "heuristic",
            is_estimate: true,
            available: false,
            team_a_probability: null,
            team_b_probability: null,
            reason: "first_innings_no_target",
          }}
        />
        <WinProbabilityCard
          data={{
            match_id: 1,
            public_id: "demo",
            team_a_id: 1,
            team_a_name: "Mumbai Strikers",
            team_b_id: 2,
            team_b_name: "Bengaluru Blazers",
            method: "heuristic",
            is_estimate: true,
            available: true,
            team_a_probability: 61.5,
            team_b_probability: 38.5,
            runs_needed: 117,
            balls_remaining: 87,
            wickets_remaining: 8,
          }}
        />
      </>
    );

    expect(screen.getByText("Batter statistics (Innings 2)")).toBeInTheDocument();
    expect(screen.getByText("Bowler statistics (Innings 2)")).toBeInTheDocument();
    expect(screen.getByText(/unavailable during the first innings/i)).toBeInTheDocument();
    expect(screen.getByText("61.5%")).toBeInTheDocument();
    expect(screen.getByText("38.5%")).toBeInTheDocument();
    expect(
      screen.getAllByText("Estimated win probability — heuristic model, not a guaranteed prediction.").length
    ).toBe(2);
  });
});

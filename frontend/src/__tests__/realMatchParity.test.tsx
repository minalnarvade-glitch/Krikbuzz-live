import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RealAnalyticsPanel, RealCommentaryPanel } from "@/components/match/real/RealMatchPanels";
import { RealMatchView } from "@/components/match/RealMatchView";
import { liveMatchesService } from "@/services/liveMatchesService";
import type { LiveMatchDetailResponse, LiveMatchScorecardResponse, RealMatchAnalyticsResponse } from "@/types/live";

function makeDetail(): LiveMatchDetailResponse {
  return {
    source: "real",
    stale: true,
    quota_exhausted: true,
    provider_status: "quota_exhausted",
    from_cache: true,
    message: "Showing cached data.",
    capabilities: {
      scorecard_supported: true,
      ball_by_ball: false,
      predictions: true,
      ai_ball_commentary: false,
      over_by_over_analytics: false,
    },
    match: {
      source: "real",
      provider: "cricketdata",
      external_id: "test-ext-1",
      series_id: "s-1",
      name: "Australia vs New Zealand, 3rd Test",
      match_type: "test",
      status_text: "Day 2: Stumps",
      normalized_status: "live",
      venue: "SCG, Sydney",
      start_time_gmt: "2026-12-26T00:00:00Z",
      teams: ["Australia", "New Zealand"],
      team_info: [],
      score: [
        { r: 225, w: 10, o: 73.3, inning: "Australia Inning 1" },
        { r: 65, w: 2, o: 24.0, inning: "New Zealand Inning 1" },
      ],
      toss_winner: "New Zealand",
      toss_choice: "bowl",
      match_winner: null,
      fantasy_enabled: true,
      bbb_enabled: false,
      has_squad: false,
      has_scorecard: true,
      match_started: true,
      match_ended: false,
      last_synced_at: "2026-12-27T08:00:00Z",
    },
  };
}

function makeScorecard(): LiveMatchScorecardResponse {
  return {
    source: "real",
    external_id: "test-ext-1",
    available: true,
    fetched_at: "2026-12-27T08:00:00Z",
    stale: true,
    quota_exhausted: true,
    scorecard: {
      scorecard: [
        {
          inning: "Australia Inning 1",
          batting: [
            {
              batsman: { id: "p1", name: "Travis Head" },
              "dismissal-text": "c Tom Latham b Kyle Jamieson",
              r: 48,
              b: 68,
              "4s": 5,
              "6s": 0,
              sr: 70.59,
            },
            {
              batsman: { id: "p2", name: "Missing Stats Batter" },
              "dismissal-text": "not out",
              r: null,
              b: null,
              "4s": null,
              "6s": null,
              sr: null,
            },
          ],
          bowling: [
            {
              bowler: { id: "b1", name: "Matt Henry" },
              o: 17,
              m: 1,
              r: 60,
              w: 2,
              wd: 0,
              nb: 1,
              eco: 3.5,
            },
          ],
          extras: {},
          totals: {},
        },
        {
          inning: "New Zealand Inning 1",
          batting: [
            {
              batsman: { id: "p3", name: "Tom Latham" },
              "dismissal-text": "c Alex Carey b Josh Hazlewood",
              r: 29,
              b: 77,
              "4s": 3,
              "6s": 0,
              sr: 37.66,
            },
          ],
          bowling: [],
          extras: { total: 5, wides: 2, noballs: 1, byes: 1, legbyes: 1 },
          totals: { r: 65, w: 2, o: 24 },
          fow: [{ wicket_number: 1, score: 42, batter: "Tom Latham", overs: "16.3" }],
        },
      ],
    },
    message: null,
  };
}

function makeAnalytics(withOvers = false): RealMatchAnalyticsResponse {
  return {
    external_id: "test-ext-1",
    provider: "cricketdata",
    normalized_status: "live",
    over_by_over_available: withOvers,
    ball_by_ball_available: false,
    unavailable_reason: withOvers
      ? null
      : "CricketData Free-tier fixtures do not provide over-by-over or ball-by-ball event feeds. No historical overs are fabricated.",
    innings_summary: [
      { index: 1, inning: "Australia Inning 1", runs: 225, wickets: 10, overs: 73.3, run_rate: 3.06, cumulative_runs: 225 },
      { index: 2, inning: "New Zealand Inning 1", runs: 65, wickets: 2, overs: 24, run_rate: 2.71, cumulative_runs: 290 },
    ],
    overs_by_inning: withOvers
      ? [
          {
            index: 1,
            inning: "Australia Inning 1",
            overs: [
              { over: 1, runs: 4, extras: 1, is_incomplete: false, cumulative_runs: 4 },
              { over: 2, runs: 6, extras: 0, is_incomplete: true, cumulative_runs: 10 },
            ],
          },
        ]
      : [],
    scorecard_available: true,
    boundaries: { fours: 8, sixes: 0, total: 8 },
    extras_total: null,
    top_batters: [],
    top_bowlers: [],
    win_probability: {
      available: false,
      method: "heuristic",
      is_estimate: true,
      kind: "insufficient_data",
      reason: "Test match context unavailable.",
      disclaimer: "Estimate only.",
      teams: [],
    },
  };
}

describe("Real Match Centre parity fixes", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders all 9 accessible tabs, dismissal-text, N/A for missing stats, Extras, FOW, and innings selector", async () => {
    vi.spyOn(liveMatchesService, "getDetail").mockResolvedValue(makeDetail());
    vi.spyOn(liveMatchesService, "getScorecard").mockResolvedValue(makeScorecard());
    vi.spyOn(liveMatchesService, "getAnalytics").mockResolvedValue(makeAnalytics(false));
    vi.spyOn(liveMatchesService, "getSummary").mockResolvedValue({
      external_id: "test-ext-1",
      provider: "cricketdata",
      source_type: "verified_snapshot_summary",
      ball_by_ball_available: false,
      label: "Snapshot Summary",
      normalized_status: "live",
      verified_winner: null,
      highlights: ["Day 2: Stumps"],
      last_synced_at: null,
    });
    vi.spyOn(liveMatchesService, "getCommentary").mockResolvedValue({
      external_id: "test-ext-1",
      provider: "cricketdata",
      available: true,
      ball_by_ball_available: false,
      source_type: "match_state_commentary",
      label: "Match-State Commentary (Fallback)",
      provider_used: "fallback",
      unavailable_reason: null,
      latest: null,
      entries: [],
      refreshed: false,
    });
    vi.spyOn(liveMatchesService, "getPredictions").mockResolvedValue(null as never);
    vi.spyOn(liveMatchesService, "getMatchLeaderboard").mockResolvedValue({ leaderboard: [], pending_predictions: 0 });
    vi.spyOn(liveMatchesService, "getOverallLeaderboard").mockResolvedValue({ leaderboard: [], pending_predictions: 0 });
    vi.spyOn(liveMatchesService, "getVotes").mockResolvedValue({
      external_id: "test-ext-1",
      is_open: true,
      total_votes: 0,
      user_vote: null,
      options: [],
    });
    vi.spyOn(liveMatchesService, "getChat").mockResolvedValue({ messages: [], has_more: false, next_before: null });

    render(<RealMatchView externalId="test-ext-1" />);

    await waitFor(() => {
      expect(screen.getByTestId("real-tab-overview")).toBeInTheDocument();
    });

    // All 9 tabs present and accessible
    const expectedTabs = [
      "overview",
      "scorecard",
      "commentary",
      "analytics",
      "insights",
      "predictions",
      "leaderboard",
      "chat",
      "summary",
    ];
    for (const id of expectedTabs) {
      expect(screen.getByTestId(`real-tab-${id}`)).toBeInTheDocument();
    }

    // Switch to Scorecard tab
    fireEvent.click(screen.getByTestId("real-tab-scorecard"));
    expect(screen.getByTestId("real-scorecard")).toBeInTheDocument();
    // Dismissal text bug fixed!
    expect(screen.getByText("c Tom Latham b Kyle Jamieson")).toBeInTheDocument();
    // Missing provider fields show N/A (not fabricated 0)
    expect(screen.getAllByText("N/A").length).toBeGreaterThanOrEqual(5);
    // Bowler wd/nb shown
    expect(screen.getByText(/wd: 0 • nb: 1/i)).toBeInTheDocument();
    // Missing extras & FOW reported honestly for Inn 1
    expect(screen.getByText(/N\/A \(not supplied by provider\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Fall of wickets unavailable from provider/i)).toBeInTheDocument();
    // Real extras & FOW shown for Inn 2
    expect(screen.getByText(/5 \(w 2, nb 1, b 1, lb 1\)/i)).toBeInTheDocument();
    expect(screen.getByText("1-42")).toBeInTheDocument();

    // Filter to Innings 2 only (normalized innings label)
    fireEvent.click(screen.getByRole("button", { name: "New Zealand · Inn 1" }));
    expect(screen.queryByText("Travis Head")).not.toBeInTheDocument();
    expect(screen.getByText("Tom Latham")).toBeInTheDocument();
  });

  it("shows honest unavailable over charts when over data is absent and N/A for null extras", () => {
    render(
      <RealAnalyticsPanel
        externalId="test-ext-1"
        analytics={makeAnalytics(false)}
        votes={{ external_id: "test-ext-1", is_open: true, total_votes: 0, user_vote: null, options: [] }}
        onVotesChange={() => undefined}
      />
    );

    expect(screen.getByTestId("real-runs-per-over")).toBeInTheDocument();
    expect(screen.getByTestId("real-cumulative-runs")).toBeInTheDocument();
    expect(screen.getByText(/Over-by-over data unavailable from provider/i)).toBeInTheDocument();
    expect(screen.getByText(/Cumulative over progression is unavailable/i)).toBeInTheDocument();
    expect(screen.getByText("N/A")).toBeInTheDocument();
    expect(screen.getByText("All Innings")).toBeInTheDocument();
  });

  it("renders commentary count, highlights LATEST, retains history newest-first, and distinguishes Gemini vs Fallback", () => {
    render(
      <RealCommentaryPanel
        commentary={{
          external_id: "test-ext-1",
          provider: "cricketdata",
          available: true,
          ball_by_ball_available: false,
          source_type: "ai_match_state_commentary",
          label: "AI Match-State Commentary",
          provider_used: "gemini",
          unavailable_reason: null,
          latest: null,
          entries: [
            {
              id: 2,
              provider: "cricketdata",
              external_id: "test-ext-1",
              snapshot_hash: "h2",
              score_snapshot_text: "Australia Inning 1: 225/10 (73.3 ov)",
              text: "Latest AI match-state summary.",
              source_provider: "gemini",
              source_label: "AI Match-State Commentary",
              source_type: "ai_match_state_commentary",
              created_at: "2026-12-27T08:10:00Z",
            },
            {
              id: 1,
              provider: "cricketdata",
              external_id: "test-ext-1",
              snapshot_hash: "h1",
              score_snapshot_text: "Australia Inning 1: 180/6 (60.0 ov)",
              text: "Earlier deterministic fallback summary.",
              source_provider: "fallback",
              source_label: "Match-State Commentary (Fallback)",
              source_type: "match_state_commentary",
              created_at: "2026-12-27T07:50:00Z",
            },
          ],
          refreshed: false,
        }}
        onRefresh={async () => undefined}
      />
    );

    expect(screen.getByTestId("real-commentary-count")).toHaveTextContent("2 snapshot(s)");
    expect(screen.getByText("LATEST")).toBeInTheDocument();
    expect(screen.getByText("Gemini")).toBeInTheDocument();
    expect(screen.getByText("Fallback")).toBeInTheDocument();
    expect(screen.getByText(/never disguised as fake balls/i)).toBeInTheDocument();
    const items = screen.getByTestId("real-commentary-list").querySelectorAll("li");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("Latest AI match-state summary.");
    expect(items[1]).toHaveTextContent("Earlier deterministic fallback summary.");
  });
});

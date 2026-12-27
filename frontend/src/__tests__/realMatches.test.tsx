import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { RealMatchView } from "@/components/match/RealMatchView";
import { MatchesView } from "@/components/matches/MatchesView";
import { useAuthStore } from "@/store/authStore";
import type { LiveMatchItem } from "@/types/live";

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const LIVE_MATCH: LiveMatchItem = {
  source: "real",
  provider: "cricketdata",
  external_id: "cd-live-1",
  series_id: "ser-1",
  name: "India vs Australia, 1st ODI",
  match_type: "odi",
  status_text: "India opt to bat",
  normalized_status: "live",
  venue: "MCG, Melbourne",
  start_time_gmt: "2026-12-26T04:00:00Z",
  teams: ["India", "Australia"],
  team_info: [
    { name: "India", shortname: "IND" },
    { name: "Australia", shortname: "AUS" },
  ],
  score: [{ r: 120, w: 2, o: 18.4, inning: "India Inning 1" }],
  toss_winner: "India",
  toss_choice: "bat",
  match_winner: null,
  fantasy_enabled: true,
  bbb_enabled: false,
  has_squad: true,
  has_scorecard: true,
  match_started: true,
  match_ended: false,
  last_synced_at: "2026-12-26T06:00:00Z",
};

const COMPLETED_MATCH: LiveMatchItem = {
  ...LIVE_MATCH,
  external_id: "cd-done-1",
  name: "England vs South Africa, 2nd T20I",
  normalized_status: "completed",
  match_type: "t20",
  match_ended: true,
  match_winner: "England",
  status_text: "England won by 5 wickets",
  teams: ["England", "South Africa"],
  team_info: [
    { name: "England", shortname: "ENG" },
    { name: "South Africa", shortname: "RSA" },
  ],
};

beforeEach(() => {
  useAuthStore
    .getState()
    .setAuth("fan-jwt", { id: 1, name: "Fan User", email: "fan@example.com", role: "fan" });
});

describe("Real Matches listing (default /matches mode)", () => {
  it("fetches /api/live/matches?status=all by default, sorts LIVE first, labels REAL, and isolates demo", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse(
        {
          source: "real",
          matches: [COMPLETED_MATCH, LIVE_MATCH],
          total: 2,
          offset: 0,
          limit: 50,
          status_filter: "all",
          stale: false,
          quota_exhausted: false,
          provider_status: "ok",
          message: null,
        },
        200
      )
    );

    render(<MatchesView />);

    expect(await screen.findByText("India vs Australia, 1st ODI")).toBeInTheDocument();
    expect(String(fetchSpy.mock.calls[0]?.[0])).toContain("/api/live/matches?status=all");
    expect(screen.getAllByText("REAL").length).toBe(2);
    expect(screen.queryByText("Mumbai Strikers")).not.toBeInTheDocument();
    expect(screen.queryByText("SIMULATED")).not.toBeInTheDocument();

    // LIVE match sorted before COMPLETED match
    const links = screen.getAllByRole("link");
    expect(links[0]).toHaveAttribute("href", "/matches/live/cd-live-1");
    expect(links[1]).toHaveAttribute("href", "/matches/live/cd-done-1");
  });

  it("applies LIVE / UPCOMING / COMPLETED filters and shows stale banner when quota exhausted", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse(
          {
            source: "real",
            matches: [LIVE_MATCH],
            total: 1,
            offset: 0,
            limit: 50,
            status_filter: "all",
            stale: true,
            quota_exhausted: true,
            provider_status: "quota_exhausted",
            message: "Daily soft limit reached; serving cached data.",
          },
          200
        )
      )
      .mockResolvedValueOnce(
        jsonResponse(
          {
            source: "real",
            matches: [],
            total: 0,
            offset: 0,
            limit: 50,
            status_filter: "upcoming",
            stale: false,
            quota_exhausted: false,
            provider_status: "ok",
            message: null,
          },
          200
        )
      );

    const user = userEvent.setup();
    render(<MatchesView />);

    expect(await screen.findByText(/Daily soft limit reached/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "UPCOMING" }));

    await waitFor(() => {
      expect(String(fetchSpy.mock.calls[1]?.[0])).toContain("/api/live/matches?status=upcoming");
    });
    expect(await screen.findByText("No upcoming real matches found")).toBeInTheDocument();
  });

  it("explains clearly when there are no live real matches and keeps Demo Mode separate", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse(
          {
            source: "real",
            matches: [COMPLETED_MATCH],
            total: 1,
            offset: 0,
            limit: 50,
            status_filter: "all",
            stale: false,
            quota_exhausted: false,
            provider_status: "ok",
            message: null,
          },
          200
        )
      )
      .mockResolvedValueOnce(
        jsonResponse(
          {
            source: "real",
            matches: [],
            total: 0,
            offset: 0,
            limit: 50,
            status_filter: "live",
            stale: false,
            quota_exhausted: false,
            provider_status: "ok",
            message: null,
          },
          200
        )
      );

    const user = userEvent.setup();
    render(<MatchesView />);

    expect(await screen.findByText("England vs South Africa, 2nd T20I")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "LIVE" }));

    expect(await screen.findByText("No live real matches right now")).toBeInTheDocument();
    expect(screen.queryByText("Mumbai Strikers")).not.toBeInTheDocument();
    expect(screen.queryByText("SIMULATED")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /open demo mode/i })).toBeInTheDocument();
  });

  it("displays normalized innings labels and prevents concatenated team names on cards", async () => {
    const messyMatch: LiveMatchItem = {
      ...COMPLETED_MATCH,
      external_id: "cd-messy-1",
      name: "UP Kings vs Real Challengers Bengaluru, Qualifier 1, Indian Softball Cricket League 2026",
      teams: ["UP Kings", "Real Challengers Bengaluru"],
      team_info: [
        { name: "UP Kings", shortname: "UK" },
        { name: "Real Challengers Bengaluru", shortname: "RCB" },
      ],
      score: [
        { r: 88, w: 6, o: 9, inning: "up kings Inning 1" },
        { r: 75, w: 8, o: 9, inning: "UP Kings,Real Challengers Bengaluru Inning 1" },
      ],
      status_text: "UP Kings won by 13 runs",
    };

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse(
        {
          source: "real",
          matches: [messyMatch],
          total: 1,
          offset: 0,
          limit: 50,
          status_filter: "all",
          stale: false,
          quota_exhausted: false,
          provider_status: "ok",
          message: null,
        },
        200
      )
    );

    render(<MatchesView />);
    expect(await screen.findByText("UP Kings · Inn 1")).toBeInTheDocument();
    expect(screen.getByText("Real Challengers Bengaluru · Inn 2")).toBeInTheDocument();
    expect(screen.queryByText(/UP Kings,Real Challengers Bengaluru/i)).not.toBeInTheDocument();
    expect(screen.getByText("UP Kings won by 13 runs")).toBeInTheDocument();
  });

  it("renders a live Test match with Yet to bat cleanly without fabricating scores", async () => {
    const liveTest: LiveMatchItem = {
      ...LIVE_MATCH,
      external_id: "aus-nz-test-mock",
      name: "Australia vs New Zealand, New Zealand tour of Australia, 2026-27",
      match_type: "test",
      status_text: "Day 2: 2nd Session - New Zealand opt to bowl",
      teams: ["Australia", "New Zealand"],
      team_info: [
        { name: "Australia", shortname: "AUS" },
        { name: "New Zealand", shortname: "NZ" },
      ],
      score: [{ r: 214, w: 7, o: 68.1, inning: "Australia Inning 1" }],
    };

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse(
        {
          source: "real",
          matches: [liveTest],
          total: 1,
          offset: 0,
          limit: 50,
          status_filter: "all",
          stale: false,
          quota_exhausted: false,
          provider_status: "ok",
          message: null,
        },
        200
      )
    );

    render(<MatchesView />);
    expect(await screen.findByText("Australia vs New Zealand, New Zealand tour of Australia, 2026-27")).toBeInTheDocument();
    expect(screen.getByText("TEST")).toBeInTheDocument();
    expect(screen.getByText("Australia · Inn 1")).toBeInTheDocument();
    expect(screen.getByText("214/7")).toBeInTheDocument();
    expect(screen.getByText("(68.1 ov)")).toBeInTheDocument();
    expect(screen.getByText("Yet to bat")).toBeInTheDocument();
    expect(screen.getByText("Day 2: 2nd Session - New Zealand opt to bowl")).toBeInTheDocument();
  });

  it("supports Load more pagination deduplicating overlapping external_ids", async () => {
    const firstBatch = Array.from({ length: 50 }, (_, i) => ({
      ...COMPLETED_MATCH,
      external_id: `pg-match-${i}`,
      name: `Match ${i}`,
    }));
    const secondBatch = [
      { ...COMPLETED_MATCH, external_id: "pg-match-49", name: "Match 49 Duplicate" },
      { ...COMPLETED_MATCH, external_id: "pg-match-50", name: "Match 50 New" },
    ];

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse(
          {
            source: "real",
            matches: firstBatch,
            total: 51,
            offset: 0,
            limit: 50,
            status_filter: "all",
            stale: true,
            quota_exhausted: false,
            provider_status: "provider_disabled",
            provider_enabled: false,
            message: "Live provider refresh is disabled (CRICKETDATA_ENABLED=false); serving cached real matches.",
          },
          200
        )
      )
      .mockResolvedValueOnce(
        jsonResponse(
          {
            source: "real",
            matches: secondBatch,
            total: 51,
            offset: 50,
            limit: 50,
            status_filter: "all",
            stale: true,
            quota_exhausted: false,
            provider_status: "provider_disabled",
            provider_enabled: false,
            message: null,
          },
          200
        )
      );

    const user = userEvent.setup();
    render(<MatchesView />);

    expect(await screen.findByTestId("real-matches-count")).toHaveTextContent(
      "Showing 50 of 51 real matches"
    );
    await user.click(screen.getByRole("button", { name: /load more/i }));

    await waitFor(() => {
      expect(String(fetchSpy.mock.calls[1]?.[0])).toContain("offset=50");
    });
    expect(await screen.findByText("Match 50 New")).toBeInTheDocument();
    expect(screen.getByTestId("real-matches-count")).toHaveTextContent(
      "Showing 51 of 51 real matches (all loaded)"
    );
  }, 15000);

  it("shows provider unavailable error with Retry and never invents matches", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse({ detail: "CRICKETDATA_API_KEY is not configured on the backend." }, 503)
    );

    render(<MatchesView />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/CRICKETDATA_API_KEY/i);
    expect(screen.getByRole("button", { name: /retry/i })).toBeInTheDocument();
    expect(screen.queryByTestId("real-matches-grid")).not.toBeInTheDocument();
  });
});

describe("RealMatchView (/matches/live/[externalId])", () => {
  function mockInteractiveEndpoints(externalId: string) {
    return (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith(`/api/live/matches/${externalId}/analytics`)) {
        return jsonResponse(
          {
            external_id: externalId,
            provider: "cricketdata",
            normalized_status: "live",
            over_by_over_available: false,
            ball_by_ball_available: false,
            unavailable_reason: "No over-by-over feed on Free plan.",
            innings_summary: [{ index: 1, inning: "India Inning 1", runs: 120, wickets: 2, overs: 18.4, run_rate: 6.43, cumulative_runs: 120 }],
            scorecard_available: false,
            boundaries: null,
            extras_total: null,
            top_batters: [],
            top_bowlers: [],
            win_probability: {
              available: false,
              method: "heuristic",
              is_estimate: true,
              kind: "insufficient_data",
              reason: "Insufficient data.",
              disclaimer: "Estimate only.",
              teams: [],
            },
          },
          200
        );
      }
      if (url.endsWith(`/api/live/matches/${externalId}/summary`)) {
        return jsonResponse(
          {
            external_id: externalId,
            provider: "cricketdata",
            source_type: "verified_snapshot_summary",
            ball_by_ball_available: false,
            label: "Snapshot Summary (No ball-by-ball feed)",
            normalized_status: "live",
            verified_winner: null,
            highlights: ["Official status: India opt to bat"],
            last_synced_at: null,
          },
          200
        );
      }
      if (url.endsWith(`/api/live/matches/${externalId}/predictions`)) {
        return jsonResponse(
          {
            external_id: externalId,
            provider: "cricketdata",
            status: "LOCKED",
            is_open: false,
            lock_rule: "Locks at match start.",
            lock_reason: "Match is underway.",
            teams: ["India", "Australia"],
            verified_winner: null,
            points_for_correct: 10,
            total_predictions: 0,
            distribution: [],
            user_prediction: null,
          },
          200
        );
      }
      if (url.endsWith(`/api/live/matches/${externalId}/leaderboard`) || url.endsWith("/api/live/leaderboard")) {
        return jsonResponse({ leaderboard: [], pending_predictions: 0 }, 200);
      }
      if (url.includes(`/api/live/matches/${externalId}/commentary`)) {
        return jsonResponse(
          {
            external_id: externalId,
            provider: "cricketdata",
            available: true,
            ball_by_ball_available: false,
            source_type: "match_state_commentary",
            label: "Match-State Commentary (Fallback)",
            provider_used: "fallback",
            unavailable_reason: null,
            latest: {
              id: 1,
              provider: "cricketdata",
              external_id: externalId,
              snapshot_hash: "snap-1",
              score_snapshot_text: "India Inning 1: 120/2 (18.4 ov)",
              text: "Match state update — India Inning 1: 120/2 in 18.4 overs.",
              source_provider: "fallback",
              source_label: "Match-State Commentary (Fallback)",
              source_type: "match_state_commentary",
              created_at: "2026-12-26T06:00:00Z",
            },
            entries: [
              {
                id: 1,
                provider: "cricketdata",
                external_id: externalId,
                snapshot_hash: "snap-1",
                score_snapshot_text: "India Inning 1: 120/2 (18.4 ov)",
                text: "Match state update — India Inning 1: 120/2 in 18.4 overs.",
                source_provider: "fallback",
                source_label: "Match-State Commentary (Fallback)",
                source_type: "match_state_commentary",
                created_at: "2026-12-26T06:00:00Z",
              },
            ],
            refreshed: false,
          },
          200
        );
      }
      if (url.endsWith(`/api/live/matches/${externalId}/votes`)) {
        return jsonResponse(
          { external_id: externalId, is_open: true, total_votes: 0, user_vote: null, options: [] },
          200
        );
      }
      if (url.includes(`/api/live/matches/${externalId}/chat`)) {
        return jsonResponse({ messages: [], has_more: false, next_before: null }, 200);
      }
      return null;
    };
  }

  it("renders organized 8-tab Real Match Centre with scorecard when available and no simulated panels", async () => {
    const fallback = mockInteractiveEndpoints("cd-live-1");
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/live/matches/cd-live-1")) {
        return jsonResponse(
          {
            source: "real",
            match: LIVE_MATCH,
            stale: false,
            quota_exhausted: false,
            capabilities: {
              scorecard_supported: true,
              ball_by_ball: false,
              predictions: false,
              ai_ball_commentary: false,
              over_by_over_analytics: false,
            },
            message: null,
          },
          200
        );
      }
      if (url.endsWith("/api/live/matches/cd-live-1/scorecard")) {
        return jsonResponse(
          {
            source: "real",
            external_id: "cd-live-1",
            available: true,
            scorecard: {
              scorecard: [
                {
                  inning: "India Inning 1",
                  totals: { r: 120, w: 2, o: 18.4 },
                  batting: [{ batsman: { id: "p1", name: "Virat Kohli" }, r: 54, b: 48, "4s": 6, "6s": 1, sr: 112.5 }],
                  bowling: [{ bowler: { id: "b1", name: "Pat Cummins" }, o: 4, m: 0, r: 22, w: 1, eco: 5.5 }],
                },
              ],
            },
            fetched_at: "2026-12-26T06:00:00Z",
            stale: false,
            quota_exhausted: false,
            message: null,
          },
          200
        );
      }
      return fallback(input) ?? jsonResponse({}, 404);
    });

    const user = userEvent.setup();
    render(<RealMatchView externalId="cd-live-1" />);

    expect(await screen.findByText("India vs Australia, 1st ODI")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "AI Commentary" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Analytics & Fan Charts" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "AI Insights" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Predictions" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Leaderboard" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Fan Chat" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Summary & Ask" })).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "AI Commentary" }));
    expect(await screen.findByTestId("real-commentary-panel")).toHaveTextContent(
      "India Inning 1: 120/2 in 18.4 overs"
    );

    await user.click(screen.getByRole("tab", { name: "Scorecard" }));
    expect(await screen.findByTestId("real-scorecard")).toHaveTextContent("Virat Kohli");
    expect(screen.getByTestId("real-scorecard")).toHaveTextContent("Pat Cummins");
    expect(screen.queryByRole("heading", { name: /Ball-by-ball feed/i })).not.toBeInTheDocument();
  });

  it("renders honest empty scorecard state when provider returns available=false", async () => {
    const fallback = mockInteractiveEndpoints("cd-live-1");
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/live/matches/cd-live-1")) {
        return jsonResponse(
          {
            source: "real",
            match: LIVE_MATCH,
            stale: false,
            quota_exhausted: false,
            capabilities: {
              scorecard_supported: false,
              ball_by_ball: false,
              predictions: false,
              ai_ball_commentary: false,
              over_by_over_analytics: false,
            },
            message: null,
          },
          200
        );
      }
      if (url.endsWith("/api/live/matches/cd-live-1/scorecard")) {
        return jsonResponse(
          {
            source: "real",
            external_id: "cd-live-1",
            available: false,
            scorecard: null,
            fetched_at: null,
            stale: false,
            quota_exhausted: false,
            message: "Scorecard is not available on the current plan.",
          },
          200
        );
      }
      return fallback(input) ?? jsonResponse({}, 404);
    });

    const user = userEvent.setup();
    render(<RealMatchView externalId="cd-live-1" />);

    expect(await screen.findByText("India vs Australia, 1st ODI")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Scorecard" }));
    expect(await screen.findByText("Scorecard unavailable")).toBeInTheDocument();
    expect(screen.getByText(/not available on the current plan/i)).toBeInTheDocument();
    expect(screen.queryByTestId("real-scorecard")).not.toBeInTheDocument();
  });

  it("shows consistent CACHED • REFRESH DISABLED badge and resets scorecard on match switch", async () => {
    const fb1 = mockInteractiveEndpoints("cd-live-1");
    const fb2 = mockInteractiveEndpoints("cd-done-1");
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/live/matches/cd-live-1")) {
        return jsonResponse(
          {
            source: "real",
            match: LIVE_MATCH,
            stale: true,
            quota_exhausted: false,
            provider_status: "provider_disabled",
            provider_enabled: false,
            from_cache: true,
            capabilities: {
              scorecard_supported: true,
              ball_by_ball: false,
              predictions: false,
              ai_ball_commentary: false,
              over_by_over_analytics: false,
            },
            message: "Live provider refresh is disabled (CRICKETDATA_ENABLED=false); serving cached match details.",
          },
          200
        );
      }
      if (url.endsWith("/api/live/matches/cd-live-1/scorecard")) {
        return jsonResponse(
          {
            source: "real",
            external_id: "cd-live-1",
            available: true,
            scorecard: {
              scorecard: [{ inning: "India Inning 1", batting: [{ batsman: { name: "Match A Batter" }, r: 40 }] }],
            },
            fetched_at: "2026-12-26T06:00:00Z",
            stale: true,
            quota_exhausted: false,
            provider_status: "provider_disabled",
            provider_enabled: false,
            from_cache: true,
            message: null,
          },
          200
        );
      }
      if (url.endsWith("/api/live/matches/cd-done-1")) {
        return jsonResponse(
          {
            source: "real",
            match: COMPLETED_MATCH,
            stale: false,
            quota_exhausted: false,
            provider_status: "provider_disabled",
            provider_enabled: false,
            from_cache: true,
            capabilities: {
              scorecard_supported: false,
              ball_by_ball: false,
              predictions: false,
              ai_ball_commentary: false,
              over_by_over_analytics: false,
            },
            message: "Live provider refresh is disabled (CRICKETDATA_ENABLED=false); serving cached match details.",
          },
          200
        );
      }
      if (url.endsWith("/api/live/matches/cd-done-1/scorecard")) {
        return jsonResponse(
          {
            source: "real",
            external_id: "cd-done-1",
            available: false,
            scorecard: null,
            fetched_at: null,
            stale: false,
            quota_exhausted: false,
            provider_status: "provider_disabled",
            provider_enabled: false,
            from_cache: true,
            message: "Scorecard is not cached for this match and live refresh is disabled.",
          },
          200
        );
      }
      return fb1(input) ?? fb2(input) ?? jsonResponse({}, 404);
    });

    const user = userEvent.setup();
    const { rerender } = render(<RealMatchView externalId="cd-live-1" />);
    expect(await screen.findByTestId("real-data-source-badge")).toHaveTextContent(
      "CACHED • REFRESH DISABLED"
    );
    await user.click(screen.getByRole("tab", { name: "Scorecard" }));
    expect(await screen.findByTestId("real-scorecard")).toHaveTextContent("Match A Batter");

    rerender(<RealMatchView externalId="cd-done-1" />);
    expect(await screen.findByText("Scorecard unavailable")).toBeInTheDocument();
    expect(screen.queryByText("Match A Batter")).not.toBeInTheDocument();
  });

  it("supports real-match winner prediction submission, commentary refresh, unavailable state, and leaderboards", async () => {
    const upcomingMatch: LiveMatchItem = {
      ...LIVE_MATCH,
      external_id: "cd-up-1",
      name: "India vs England, 1st T20I",
      match_type: "t20",
      normalized_status: "upcoming",
      status_text: "Match not started",
      match_started: false,
      match_ended: false,
      teams: ["India", "England"],
      score: [],
    };
    let savedPick: string | null = null;
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.endsWith("/api/live/matches/cd-up-1")) {
        return jsonResponse(
          {
            source: "real",
            match: upcomingMatch,
            stale: false,
            quota_exhausted: false,
            capabilities: {
              scorecard_supported: false,
              ball_by_ball: false,
              predictions: false,
              ai_ball_commentary: false,
              over_by_over_analytics: false,
            },
            message: null,
          },
          200
        );
      }
      if (url.endsWith("/api/live/matches/cd-up-1/scorecard")) {
        return jsonResponse({ source: "real", external_id: "cd-up-1", available: false, scorecard: null, fetched_at: null, stale: false, quota_exhausted: false, message: null }, 200);
      }
      if (url.includes("/api/live/matches/cd-up-1/commentary")) {
        return jsonResponse(
          {
            external_id: "cd-up-1",
            provider: "cricketdata",
            available: false,
            ball_by_ball_available: false,
            source_type: "unavailable",
            label: "Match-State Commentary",
            provider_used: null,
            unavailable_reason: "Insufficient verified score or status data cached yet.",
            latest: null,
            entries: [],
            refreshed: false,
          },
          200
        );
      }
      if (url.endsWith("/api/live/matches/cd-up-1/predictions") && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as { predicted_winner: string };
        savedPick = body.predicted_winner;
        return jsonResponse({ id: 1, predicted_winner: savedPick, status: "pending", is_correct: null, points_awarded: null }, 201);
      }
      if (url.endsWith("/api/live/matches/cd-up-1/predictions")) {
        return jsonResponse(
          {
            external_id: "cd-up-1",
            provider: "cricketdata",
            status: "OPEN",
            is_open: true,
            lock_rule: "Open before match start.",
            lock_reason: null,
            teams: ["India", "England"],
            verified_winner: null,
            points_for_correct: 10,
            total_predictions: savedPick ? 1 : 0,
            distribution: savedPick
              ? [
                  { team: "India", count: savedPick === "India" ? 1 : 0, percentage: savedPick === "India" ? 100 : 0 },
                  { team: "England", count: savedPick === "England" ? 1 : 0, percentage: savedPick === "England" ? 100 : 0 },
                ]
              : [],
            user_prediction: savedPick
              ? { id: 1, predicted_winner: savedPick, status: "pending", is_correct: null, points_awarded: null, created_at: null }
              : null,
          },
          200
        );
      }
      if (url.endsWith("/api/live/matches/cd-up-1/leaderboard")) {
        return jsonResponse({ leaderboard: [], pending_predictions: savedPick ? 1 : 0 }, 200);
      }
      if (url.endsWith("/api/live/leaderboard")) {
        return jsonResponse(
          {
            leaderboard: [{ rank: 1, name: "Verified Fan", points: 10, correct: 1, total_predictions: 1 }],
            pending_predictions: savedPick ? 1 : 0,
          },
          200
        );
      }
      if (url.endsWith("/api/live/matches/cd-up-1/analytics")) {
        return jsonResponse(
          {
            external_id: "cd-up-1",
            provider: "cricketdata",
            normalized_status: "upcoming",
            over_by_over_available: false,
            ball_by_ball_available: false,
            unavailable_reason: "No overs yet.",
            innings_summary: [],
            scorecard_available: false,
            boundaries: null,
            extras_total: null,
            top_batters: [],
            top_bowlers: [],
            win_probability: { available: false, method: "heuristic", is_estimate: true, kind: "pre_match_unavailable", reason: "Unavailable.", disclaimer: "No fake odds.", teams: [] },
          },
          200
        );
      }
      if (url.endsWith("/api/live/matches/cd-up-1/summary")) {
        return jsonResponse({ external_id: "cd-up-1", provider: "cricketdata", source_type: "verified_snapshot_summary", ball_by_ball_available: false, label: "Snapshot Summary", normalized_status: "upcoming", verified_winner: null, highlights: [], last_synced_at: null }, 200);
      }
      if (url.endsWith("/api/live/matches/cd-up-1/votes")) {
        return jsonResponse({ external_id: "cd-up-1", is_open: true, total_votes: 0, user_vote: null, options: [] }, 200);
      }
      if (url.includes("/api/live/matches/cd-up-1/chat")) {
        return jsonResponse({ messages: [], has_more: false, next_before: null }, 200);
      }
      return jsonResponse({}, 404);
    });

    const user = userEvent.setup();
    render(<RealMatchView externalId="cd-up-1" />);
    expect(await screen.findByText("India vs England, 1st T20I")).toBeInTheDocument();

    // Commentary unavailable state + refresh action
    await user.click(screen.getByRole("tab", { name: "AI Commentary" }));
    expect(await screen.findByTestId("real-commentary-unavailable")).toHaveTextContent(
      "Insufficient verified score or status data cached yet."
    );
    await user.click(screen.getByRole("button", { name: /refresh commentary/i }));
    await waitFor(() => {
      expect(fetchSpy.mock.calls.filter((c) => String(c[0]).includes("/commentary")).length).toBeGreaterThanOrEqual(2);
    });

    // Submit real-match winner prediction
    await user.click(screen.getByRole("tab", { name: "Predictions" }));
    await user.click(screen.getByRole("button", { name: "India" }));
    await user.click(screen.getByRole("button", { name: "Submit winner prediction" }));
    expect(await screen.findByText(/Pending verified match result/i)).toBeInTheDocument();

    // Leaderboard shows pending state for this match and scored user on All Real Matches
    await user.click(screen.getByRole("tab", { name: "Leaderboard" }));
    expect(await screen.findByText(/1 prediction\(s\) waiting for a verified completed match result/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "All Real Matches" }));
    expect(await screen.findByText("Verified Fan")).toBeInTheDocument();
    expect(screen.getByText("10 pts")).toBeInTheDocument();
  });

  it("shows CACHED • TIMEOUT badge, last updated timestamp, and preserves cached match on manual refresh timeout", async () => {
    const fb = mockInteractiveEndpoints("cd-live-1");
    let detailCalls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/live/matches/cd-live-1")) {
        detailCalls += 1;
        if (detailCalls === 1) {
          return jsonResponse(
            {
              source: "real",
              match: LIVE_MATCH,
              stale: true,
              quota_exhausted: false,
              provider_status: "provider_timeout",
              provider_enabled: true,
              from_cache: true,
              retry_after_seconds: 30,
              capabilities: {
                scorecard_supported: true,
                ball_by_ball: false,
                predictions: false,
                ai_ball_commentary: false,
                over_by_over_analytics: false,
              },
              message: "CricketData provider timed out. Showing cached data.",
            },
            200
          );
        }
        return jsonResponse({ detail: "CricketData provider request timed out." }, 504);
      }
      if (url.endsWith("/api/live/matches/cd-live-1/scorecard")) {
        return jsonResponse(
          {
            source: "real",
            external_id: "cd-live-1",
            available: true,
            scorecard: {
              scorecard: [{ inning: "India Inning 1", batting: [{ batsman: { name: "Cached Star" }, r: 61 }] }],
            },
            fetched_at: "2026-12-26T06:00:00Z",
            stale: true,
            quota_exhausted: false,
            provider_status: "provider_timeout",
            provider_enabled: true,
            from_cache: true,
            message: "Showing cached scorecard.",
          },
          200
        );
      }
      return fb(input) ?? jsonResponse({}, 404);
    });

    const user = userEvent.setup();
    render(<RealMatchView externalId="cd-live-1" />);
    expect(await screen.findByTestId("real-data-source-badge")).toHaveTextContent(
      "CACHED • TIMEOUT"
    );
    expect(screen.getByTestId("real-last-updated")).toHaveTextContent(/Last updated:/i);
    expect(screen.getByText(/Showing cached data/i)).toBeInTheDocument();

    // Manual Refresh timeout (504) preserves cached match on screen instead of blanking to ErrorState
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText(/Refresh failed — showing cached data/i)).toBeInTheDocument();
    expect(screen.getByText("India vs Australia, 1st ODI")).toBeInTheDocument();
    expect(screen.getByText("120/2")).toBeInTheDocument();
  });

  it("pauses MatchesView background polling when provider returns timeout cooldown or provider_disabled", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
        jsonResponse(
          {
            source: "real",
            matches: [LIVE_MATCH],
            total: 1,
            offset: 0,
            limit: 50,
            status_filter: "all",
            stale: true,
            quota_exhausted: false,
            provider_status: "provider_timeout",
            provider_enabled: true,
            last_successful_refresh: "2026-12-26T06:00:00Z",
            retry_after_seconds: 180,
            message: "CricketData provider timed out. Showing cached data.",
          },
          200
        )
      );

      render(<MatchesView />);
      expect(await screen.findByTestId("real-matches-status-banner")).toHaveTextContent(
        /Provider timeout:/i
      );
      expect(screen.getByTestId("real-matches-status-banner")).toHaveTextContent(
        /Last updated:/i
      );
      expect(fetchSpy).toHaveBeenCalledTimes(1);

      // Advance 65s (< 180s cooldown) -> background poll MUST NOT fire upstream request
      await vi.advanceTimersByTimeAsync(65_000);
      expect(fetchSpy).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });
});

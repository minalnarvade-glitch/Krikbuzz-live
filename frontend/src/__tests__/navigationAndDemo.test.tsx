import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import HomePage from "@/app/page";
import { Navigation } from "@/components/layout/Navigation";
import { MatchHeader } from "@/components/match/MatchHeader";
import { useAuthStore } from "@/store/authStore";
import type { MatchDetail } from "@/types/match";

let mockPathname = "/";

vi.mock("next/navigation", () => ({
  usePathname: () => mockPathname,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const BASE_DEMO_DETAIL: MatchDetail = {
  id: 42,
  slug: "demo",
  public_id: "demo",
  team_a: { id: 1, name: "Mumbai Strikers", short_name: "MBS", city: "Mumbai" },
  team_b: { id: 2, name: "Chennai Kings", short_name: "CHK", city: "Chennai" },
  batting_team: { id: 1, name: "Mumbai Strikers", short_name: "MBS", city: "Mumbai" },
  bowling_team: { id: 2, name: "Chennai Kings", short_name: "CHK", city: "Chennai" },
  overs: 5,
  match_type: "T20",
  venue: "Wankhede Stadium",
  status: "live",
  match_state: "innings_1",
  current_inning: 1,
  runs: 18,
  wickets: 1,
  current_overs: "2.1",
  legal_balls: 13,
  run_rate: 8.31,
  target: null,
  result: null,
  scorecard: { match_id: 42, innings: {} },
  progress: {
    current_over: 2,
    current_ball: 1,
    striker_id: null,
    non_striker_id: null,
    current_bowler_id: null,
    striker_name: null,
    non_striker_name: null,
    bowler_name: null,
    batting_team_id: 1,
    bowling_team_id: 2,
    innings_completed: false,
  },
  fall_of_wickets: { inning_1: [], inning_2: [] },
};

beforeEach(() => {
  mockPathname = "/";
  useAuthStore
    .getState()
    .setAuth("fan-jwt", { id: 1, name: "Fan User", email: "fan@example.com", role: "fan" });
});

describe("Navigation Live Demo discoverability", () => {
  it("preserves Home and Matches and renders Live Demo SIMULATED link on desktop and mobile", () => {
    const { rerender } = render(<Navigation />);
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/");
    expect(screen.getByRole("link", { name: "Matches" })).toHaveAttribute("href", "/matches");
    const demoLink = screen.getByRole("link", { name: /live demo.*simulated/i });
    expect(demoLink).toHaveAttribute("href", "/matches/demo");

    // On /matches/demo, Live Demo is active and Matches is not double-highlighted
    mockPathname = "/matches/demo";
    rerender(<Navigation mobile />);
    expect(screen.getByRole("link", { name: /live demo.*simulated/i }).className).toContain(
      "text-pitch-400"
    );
    expect(screen.getByRole("link", { name: "Matches" }).className).not.toContain(
      "text-pitch-400"
    );
  });
});

describe("HomePage Live Demo CTA", () => {
  it("displays Explore Live Demo Match Centre CTA labeled SIMULATED DEMO", () => {
    render(<HomePage />);
    const cta = screen.getByRole("link", { name: /explore live demo match centre/i });
    expect(cta).toHaveAttribute("href", "/matches/demo");
    expect(cta).toHaveTextContent("SIMULATED DEMO");
  });
});

describe("MatchHeader SIMULATED badge", () => {
  it("shows explicit SIMULATED badge for demo and archived demo matches", () => {
    const { rerender } = render(
      <MatchHeader match={BASE_DEMO_DETAIL} connectionState="LIVE" liveSummary={null} />
    );
    expect(screen.getByTestId("simulated-match-badge")).toHaveTextContent("SIMULATED");

    rerender(
      <MatchHeader
        match={{ ...BASE_DEMO_DETAIL, slug: "demo-archive-42-123", public_id: "42" }}
        connectionState="DISCONNECTED"
        liveSummary={null}
      />
    );
    expect(screen.getByTestId("simulated-match-badge")).toHaveTextContent("SIMULATED");

    rerender(
      <MatchHeader
        match={{ ...BASE_DEMO_DETAIL, slug: null, public_id: "99" }}
        connectionState="LIVE"
        liveSummary={null}
      />
    );
    expect(screen.queryByTestId("simulated-match-badge")).not.toBeInTheDocument();
  });
});

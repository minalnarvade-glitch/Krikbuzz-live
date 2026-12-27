import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { MatchesView } from "@/components/matches/MatchesView";
import { useAuthStore } from "@/store/authStore";
import type { MatchSummary } from "@/types/api";

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const SAMPLE_DEMO_MATCH: MatchSummary = {
  id: 1,
  slug: "demo",
  public_id: "demo",
  team_a: { id: 1, name: "Mumbai Strikers", short_name: "MS", city: "Mumbai" },
  team_b: { id: 2, name: "Bengaluru Blazers", short_name: "BB", city: "Bengaluru" },
  overs: 20,
  match_type: "T20",
  venue: "Wankhede Stadium",
  status: "live",
  match_state: "innings_1",
  current_inning: 1,
  runs: 48,
  wickets: 2,
  current_overs: "5.3",
  legal_balls: 33,
  run_rate: 8.73,
  target: null,
  result: null,
};

function emptyRealResponse() {
  return jsonResponse(
    {
      source: "real",
      matches: [],
      total: 0,
      offset: 0,
      limit: 50,
      status_filter: "all",
      stale: false,
      quota_exhausted: false,
      provider_status: "ok",
      message: null,
    },
    200
  );
}

beforeEach(() => {
  useAuthStore
    .getState()
    .setAuth("fan-jwt", { id: 1, name: "Fan User", email: "fan@example.com", role: "fan" });
});

describe("MatchesView (Demo Mode tab)", () => {
  it("shows loading state while fetching demo matches", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(emptyRealResponse())
      .mockReturnValueOnce(new Promise(() => {}));

    const user = userEvent.setup();
    render(<MatchesView />);
    await user.click(screen.getByRole("tab", { name: /demo mode/i }));

    expect(await screen.findByRole("status")).toHaveTextContent("Loading simulated demo matches...");
  });

  it("renders empty state honestly when demo backend returns []", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(emptyRealResponse())
      .mockResolvedValueOnce(jsonResponse([], 200));

    const user = userEvent.setup();
    render(<MatchesView />);
    await user.click(screen.getByRole("tab", { name: /demo mode/i }));

    expect(await screen.findByText("No simulated demo matches available")).toBeInTheDocument();
    expect(screen.queryByTestId("demo-matches-grid")).not.toBeInTheDocument();
  });

  it("renders SIMULATED match cards linking to /matches/demo", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(emptyRealResponse())
      .mockResolvedValueOnce(jsonResponse([SAMPLE_DEMO_MATCH], 200));

    const user = userEvent.setup();
    render(<MatchesView />);
    await user.click(screen.getByRole("tab", { name: /demo mode/i }));

    expect(await screen.findByText("Mumbai Strikers")).toBeInTheDocument();
    expect(screen.getByText("Bengaluru Blazers")).toBeInTheDocument();
    expect(screen.getAllByText("SIMULATED").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("48/2 (5.3 ov)")).toBeInTheDocument();

    const link = screen.getByRole("link", { name: /mumbai strikers/i });
    expect(link).toHaveAttribute("href", "/matches/demo");
  });

  it("shows error state with retry when demo backend fails", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(emptyRealResponse())
      .mockResolvedValueOnce(jsonResponse({}, 500))
      .mockResolvedValueOnce(jsonResponse([SAMPLE_DEMO_MATCH], 200));

    const user = userEvent.setup();
    render(<MatchesView />);
    await user.click(screen.getByRole("tab", { name: /demo mode/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Server error. Please try again shortly.");

    await user.click(screen.getByRole("button", { name: /try again/i }));
    await waitFor(() => {
      expect(screen.getByText("Mumbai Strikers")).toBeInTheDocument();
    });
    expect(fetchSpy).toHaveBeenCalledTimes(3);
  });
});

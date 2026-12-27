import { describe, expect, it } from "vitest";

import {
  findTeamShortName,
  formatMatchScores,
  formatScheduledDate,
  formatScorecardInningLabels,
  resolveDisplayStatus,
  sortRealMatches,
} from "@/lib/cricketFormat";
import type { LiveMatchItem } from "@/types/live";

function makeMatch(overrides: Partial<LiveMatchItem> = {}): LiveMatchItem {
  return {
    source: "real",
    provider: "cricketdata",
    external_id: "m-1",
    series_id: null,
    name: "UP Kings vs Real Challengers Bengaluru",
    match_type: "t20",
    status_text: "UP Kings won by 13 runs",
    normalized_status: "completed",
    venue: "Acharya Stadium, Bengaluru",
    start_time_gmt: "2026-12-26T10:00:00Z",
    teams: ["UP Kings", "Real Challengers Bengaluru"],
    team_info: [
      { name: "UP Kings", shortname: "UK" },
      { name: "Real Challengers Bengaluru", shortname: "RCB" },
    ],
    score: [],
    toss_winner: null,
    toss_choice: null,
    match_winner: null,
    fantasy_enabled: true,
    bbb_enabled: false,
    has_squad: false,
    has_scorecard: false,
    match_started: true,
    match_ended: true,
    last_synced_at: null,
    ...overrides,
  };
}

describe("formatMatchScores", () => {
  it("normalizes CricketData lowercase and comma-concatenated inning labels without mutating source", () => {
    const rawScore = [
      { r: 88, w: 6, o: 9, inning: "up kings Inning 1" },
      { r: 75, w: 8, o: 9, inning: "UP Kings,Real Challengers Bengaluru Inning 1" },
    ];
    const match = makeMatch({ score: rawScore });
    const formatted = formatMatchScores(match);

    expect(formatted).toHaveLength(2);
    expect(formatted[0]?.label).toBe("UP Kings · Inn 1");
    expect(formatted[0]?.scoreText).toBe("88/6");
    expect(formatted[0]?.oversText).toBe("9 ov");
    expect(formatted[1]?.label).toBe("Real Challengers Bengaluru · Inn 2");
    expect(formatted[1]?.scoreText).toBe("75/8");
    expect(formatted[1]?.oversText).toBe("9 ov");
    expect(formatted[1]?.rawLabel).toBe("UP Kings,Real Challengers Bengaluru Inning 1");

    // Raw provider payload remains untouched
    expect(match.score[0]?.inning).toBe("up kings Inning 1");
    expect(match.score[1]?.inning).toBe("UP Kings,Real Challengers Bengaluru Inning 1");
  });

  it("handles concatenated label appearing first via two-pass resolution", () => {
    const match = makeMatch({
      teams: ["India Women U19", "Bangladesh Women U19"],
      score: [
        { r: 141, w: 4, o: 20, inning: "India Women U19,Bangladesh Women U19 Inning 1" },
        { r: 86, w: 10, o: 17.3, inning: "bangladesh women u19 Inning 1" },
      ],
    });
    const formatted = formatMatchScores(match);
    expect(formatted[0]?.label).toBe("India Women U19 · Inn 1");
    expect(formatted[1]?.label).toBe("Bangladesh Women U19 · Inn 2");
  });

  it("preserves legitimate multi-innings numbering for Test matches", () => {
    const labels = formatScorecardInningLabels(
      ["India Inning 1", "Australia Inning 1", "India Inning 2"],
      { teams: ["India", "Australia"], match_type: "test" }
    );
    expect(labels).toEqual(["India · Inn 1", "Australia · Inn 1", "India · Inn 2"]);
  });

  it("handles missing runs, wickets, overs, and inning labels safely", () => {
    const match = makeMatch({
      teams: ["Team Alpha", "Team Beta"],
      score: [
        {},
        { r: 145, o: 20, inning: "" },
        { r: "74" as unknown as number, w: "6" as unknown as number },
        { r: 0, w: 0, o: 0, inning: "Team Alpha Inning 1" },
      ],
    });
    const formatted = formatMatchScores(match);
    expect(formatted[0]?.scoreText).toBe("—");
    expect(formatted[0]?.oversText).toBeNull();
    expect(formatted[0]?.label).toBe("Team Alpha · Inn 1");
    expect(formatted[1]?.scoreText).toBe("145");
    expect(formatted[1]?.oversText).toBe("20 ov");
    expect(formatted[2]?.scoreText).toBe("74/6");
    expect(formatted[2]?.oversText).toBeNull();
    expect(formatted[3]?.scoreText).toBe("0/0");
    expect(formatted[3]?.oversText).toBe("0 ov");
  });
});

describe("resolveDisplayStatus", () => {
  it("never infers LIVE from match_started alone when ended or status text indicates completed/upcoming", () => {
    expect(
      resolveDisplayStatus(
        makeMatch({ match_started: true, match_ended: true, normalized_status: "live", status_text: "" })
      )
    ).toBe("completed");
    expect(
      resolveDisplayStatus(
        makeMatch({
          match_started: true,
          match_ended: false,
          normalized_status: "live",
          status_text: "India won by 4 wkts",
        })
      )
    ).toBe("completed");
    expect(
      resolveDisplayStatus(
        makeMatch({
          match_started: true,
          match_ended: false,
          normalized_status: "live",
          status_text: "Match tied",
        })
      )
    ).toBe("completed");
    expect(
      resolveDisplayStatus(
        makeMatch({
          match_started: true,
          match_ended: false,
          normalized_status: "live",
          status_text: "No result",
        })
      )
    ).toBe("completed");
    expect(
      resolveDisplayStatus(
        makeMatch({
          match_started: true,
          match_ended: false,
          normalized_status: "live",
          status_text: "Match not started",
        })
      )
    ).toBe("upcoming");
    expect(
      resolveDisplayStatus(
        makeMatch({
          match_started: true,
          match_ended: false,
          normalized_status: "live",
          status_text: "India need 24 runs to win",
        })
      )
    ).toBe("live");
    expect(
      resolveDisplayStatus(
        makeMatch({
          match_started: true,
          match_ended: false,
          normalized_status: "live",
          status_text: "Australia won the toss and opted to bat",
        })
      )
    ).toBe("live");
  });
});

describe("sortRealMatches & date/shortname helpers", () => {
  it("orders LIVE first, then UPCOMING, then COMPLETED newest first (missing dates last)", () => {
    const items = [
      makeMatch({ external_id: "done-old", normalized_status: "completed", match_ended: true, start_time_gmt: "2026-12-20T00:00:00Z" }),
      makeMatch({ external_id: "done-none", normalized_status: "completed", match_ended: true, start_time_gmt: null }),
      makeMatch({ external_id: "done-new", normalized_status: "completed", match_ended: true, start_time_gmt: "2026-12-26T00:00:00Z" }),
      makeMatch({ external_id: "up-1", normalized_status: "upcoming", match_started: false, match_ended: false, status_text: "Starts in 2 hrs", start_time_gmt: "2026-12-28T00:00:00Z" }),
      makeMatch({ external_id: "live-1", normalized_status: "live", match_started: true, match_ended: false, status_text: "India opt to bat", start_time_gmt: "2026-12-24T00:00:00Z" }),
    ];
    expect(sortRealMatches(items).map((m) => m.external_id)).toEqual([
      "live-1",
      "up-1",
      "done-new",
      "done-old",
      "done-none",
    ]);
  });

  it("handles invalid dates and long shortnames safely", () => {
    expect(formatScheduledDate("not-a-date")).toBeNull();
    expect(formatScheduledDate(null)).toBeNull();
    expect(formatScheduledDate("2026-12-26T10:00:00Z")).toBeTruthy();

    const m = makeMatch({
      team_info: [{ name: "India Women U19", shortname: "IND W-U19" }],
    });
    expect(findTeamShortName(m, "India Women U19")).toBe("IND W-U19");
    expect(findTeamShortName(m, "Maharashtra Super Strikers")).toBe("MSS");
  });
});

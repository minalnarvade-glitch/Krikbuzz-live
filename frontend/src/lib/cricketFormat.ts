/**
 * Pure display & normalization helpers for real CricketData (CricAPI) fixtures.
 *
 * Strictly read-only presentation helpers: never mutates or fabricates provider
 * data, and keeps raw provider strings available for tooltips/debugging.
 */

import type { LiveMatchItem, LiveScoreInning } from "@/types/live";

export type NormalizedMatchStatus = "live" | "upcoming" | "completed";

export interface FormattedScoreInning {
  key: string;
  label: string;
  teamLabel: string;
  inningNumber: number | null;
  scoreText: string;
  oversText: string | null;
  runs: number | null;
  wickets: number | null;
  overs: number | null;
  rawLabel: string | null;
  hasScore: boolean;
}

const COMPLETED_STATUS_RE =
  /(\bwon\b(?!\s+(?:the\s+)?toss\b)|\bmatch\s+(?:tied|drawn|abandoned|cancelled|canceled|over|ended)\b|\bno\s+result\b|\bcalled\s+off\b|\bwalkover\b|\babandoned\s+due\s+to\b|\bresult\s*:)/i;
const UPCOMING_STATUS_RE =
  /(\bmatch\s+not\s+started\b|\bnot\s+started\b|\bstarts?\s+(?:at|in|on)\b|\bscheduled\b|\bupcoming\b)/i;

const INNING_SUFFIX_RE = /\s*(?:[-–—]?\s*)?(?:inning(?:s)?)\s*(\d+)\s*$/i;
const ORDINAL_INNING_RE = /\s*(\d+)(?:st|nd|rd|th)\s+inning(?:s)?\s*$/i;

const STATUS_RANK: Record<string, number> = {
  live: 0,
  upcoming: 1,
  completed: 2,
};

const KNOWN_ACRONYMS = new Set([
  "UP",
  "UK",
  "RCB",
  "CSK",
  "MI",
  "KKR",
  "SRH",
  "DC",
  "PBKS",
  "RR",
  "GT",
  "LSG",
  "IND",
  "AUS",
  "ENG",
  "PAK",
  "NZ",
  "SA",
  "RSA",
  "SL",
  "BAN",
  "WI",
  "AFG",
  "ZIM",
  "IRE",
  "SCO",
  "NED",
  "USA",
  "UAE",
  "PDC",
  "IPL",
  "BBL",
  "PSL",
  "WPL",
]);

function toFiniteNumber(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value.trim());
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

/**
 * Determine accurate display status from `match_ended`, provider `status_text`,
 * `normalized_status`, and `match_started`. Never marks a match LIVE when
 * `match_ended` is true or provider text indicates completed/not-started.
 */
export function resolveDisplayStatus(
  match: Pick<
    LiveMatchItem,
    "match_started" | "match_ended" | "status_text" | "normalized_status"
  >
): NormalizedMatchStatus {
  if (match.match_ended) return "completed";

  const statusText = (match.status_text ?? "").trim();
  if (statusText) {
    if (COMPLETED_STATUS_RE.test(statusText)) return "completed";
    if (UPCOMING_STATUS_RE.test(statusText)) return "upcoming";
  }

  const normalized = (match.normalized_status ?? "").toLowerCase();
  if (normalized === "completed") return "completed";
  if (normalized === "upcoming") return "upcoming";
  if (normalized === "live" && match.match_started) return "live";

  return match.match_started ? "live" : "upcoming";
}

function smartCaseTeamName(raw: string): string {
  const trimmed = raw.trim().replace(/\s+/g, " ");
  if (!trimmed) return "";
  // Only adjust casing when the provider sent an entirely lowercase string
  if (trimmed !== trimmed.toLowerCase()) return trimmed;
  return trimmed
    .split(" ")
    .map((word) => {
      const upper = word.toUpperCase();
      if (KNOWN_ACRONYMS.has(upper) || /^U\d{2}$/i.test(word)) {
        return upper;
      }
      return word.charAt(0).toUpperCase() + word.slice(1);
    })
    .join(" ");
}

function canonicalizeTeamName(candidate: string, teams: string[]): string {
  const trimmed = candidate.trim().replace(/\s+/g, " ");
  if (!trimmed) return "";
  const matched = teams.find((t) => t.trim().toLowerCase() === trimmed.toLowerCase());
  if (matched) return matched.trim();
  return smartCaseTeamName(trimmed);
}

function parseRawInning(raw: string | undefined | null): {
  candidates: string[];
  inningNum: number | null;
} {
  if (!raw || typeof raw !== "string") {
    return { candidates: [], inningNum: null };
  }
  let text = raw.trim().replace(/\s+/g, " ");
  if (!text) return { candidates: [], inningNum: null };

  let inningNum: number | null = null;
  const suffixMatch = text.match(INNING_SUFFIX_RE);
  if (suffixMatch) {
    inningNum = toFiniteNumber(suffixMatch[1]);
    text = text.slice(0, suffixMatch.index).trim();
  } else {
    const ordMatch = text.match(ORDINAL_INNING_RE);
    if (ordMatch) {
      inningNum = toFiniteNumber(ordMatch[1]);
      text = text.slice(0, ordMatch.index).trim();
    }
  }

  const seen = new Set<string>();
  const candidates: string[] = [];
  for (const part of text.split(",")) {
    const cleaned = part.trim().replace(/\s+/g, " ");
    if (!cleaned) continue;
    const key = cleaned.toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      candidates.push(cleaned);
    }
  }
  return { candidates, inningNum };
}

function resolveInningTeamNames(
  rawLabels: Array<string | null | undefined>,
  teams: string[]
): Array<{ teamLabel: string; inningNum: number | null }> {
  const parsed = rawLabels.map((raw) => parseRawInning(raw));

  // Pass 1: collect canonical team names unambiguously claimed by single-team entries
  const claimedLower = new Set<string>();
  for (const entry of parsed) {
    if (entry.candidates.length === 1) {
      const canonical = canonicalizeTeamName(entry.candidates[0] ?? "", teams);
      if (canonical) claimedLower.add(canonical.toLowerCase());
    }
  }

  // Pass 2: build clean single-team labels without duplicating/concatenating already-claimed teams
  return parsed.map((entry, idx) => {
    if (entry.candidates.length === 0) {
      const fallbackTeam = teams[idx] ? teams[idx].trim() : `Innings ${idx + 1}`;
      return { teamLabel: fallbackTeam, inningNum: entry.inningNum };
    }

    const canonicalCandidates = entry.candidates
      .map((c) => canonicalizeTeamName(c, teams))
      .filter(Boolean);

    if (canonicalCandidates.length === 1) {
      return { teamLabel: canonicalCandidates[0] ?? `Innings ${idx + 1}`, inningNum: entry.inningNum };
    }

    // Multi-team concatenated string from CricketData (e.g. "UP Kings,Real Challengers Bengaluru")
    const unclaimed = canonicalCandidates.filter((c) => !claimedLower.has(c.toLowerCase()));
    if (unclaimed.length === 1) {
      claimedLower.add(unclaimed[0]!.toLowerCase());
      return { teamLabel: unclaimed[0]!, inningNum: entry.inningNum };
    }

    // If still ambiguous (e.g. neither team claimed elsewhere), match by team list slot or deduplicate cleanly
    const slotMatch = teams[idx]
      ? canonicalCandidates.find((c) => c.toLowerCase() === teams[idx]!.trim().toLowerCase())
      : undefined;
    if (slotMatch) {
      claimedLower.add(slotMatch.toLowerCase());
      return { teamLabel: slotMatch, inningNum: entry.inningNum };
    }

    return {
      teamLabel: unclaimed.length > 0 ? unclaimed.join(" / ") : canonicalCandidates.join(" / "),
      inningNum: entry.inningNum,
    };
  });
}

function formatInningDisplayLabel(
  teamLabel: string,
  inningNum: number | null,
  idx: number,
  allInningNums: Array<number | null>,
  isMultiDay: boolean
): string {
  // For limited-overs matches where CricketData repeats "Inning 1" on both entries,
  // display sequential Inn 1 / Inn 2 so users aren't confused.
  const repeatedOne =
    !isMultiDay &&
    allInningNums.length >= 2 &&
    allInningNums.every((n) => n === 1 || n === null);

  const displayNum = repeatedOne ? idx + 1 : inningNum ?? idx + 1;
  if (/^Innings \d+$/i.test(teamLabel)) {
    return teamLabel;
  }
  return `${teamLabel} · Inn ${displayNum}`;
}

export function formatScoreValues(inn: Pick<LiveScoreInning, "r" | "w" | "o">): {
  runs: number | null;
  wickets: number | null;
  overs: number | null;
  scoreText: string;
  oversText: string | null;
  hasScore: boolean;
} {
  const runs = toFiniteNumber(inn.r);
  const wickets = toFiniteNumber(inn.w);
  const overs = toFiniteNumber(inn.o);

  if (runs === null) {
    return {
      runs: null,
      wickets,
      overs,
      scoreText: "—",
      oversText: overs !== null ? `${overs} ov` : null,
      hasScore: false,
    };
  }

  const scoreText = wickets !== null ? `${runs}/${wickets}` : `${runs}`;
  const oversText = overs !== null ? `${overs} ov` : null;
  return { runs, wickets, overs, scoreText, oversText, hasScore: true };
}

/**
 * Format a match's `score[]` array into clean, normalized display entries
 * without altering the stored provider payload.
 */
export function formatMatchScores(
  match: Pick<LiveMatchItem, "score" | "teams" | "match_type">
): FormattedScoreInning[] {
  const scores = Array.isArray(match.score) ? match.score : [];
  if (scores.length === 0) return [];

  const teams = Array.isArray(match.teams) ? match.teams.filter((t) => typeof t === "string") : [];
  const isMultiDay = (match.match_type ?? "").trim().toLowerCase() === "test";
  const rawLabels = scores.map((s) => (typeof s?.inning === "string" ? s.inning : null));
  const resolved = resolveInningTeamNames(rawLabels, teams);
  const allInningNums = resolved.map((r) => r.inningNum);

  return scores.map((inn, idx) => {
    const info = resolved[idx]!;
    const values = formatScoreValues(inn ?? {});
    const label = formatInningDisplayLabel(
      info.teamLabel,
      info.inningNum,
      idx,
      allInningNums,
      isMultiDay
    );
    return {
      key: `${rawLabels[idx] ?? "inn"}-${idx}`,
      label,
      teamLabel: info.teamLabel,
      inningNumber: info.inningNum,
      scoreText: values.scoreText,
      oversText: values.oversText,
      runs: values.runs,
      wickets: values.wickets,
      overs: values.overs,
      rawLabel: rawLabels[idx] ?? null,
      hasScore: values.hasScore,
    };
  });
}

/**
 * Normalize scorecard inning headings using the same deduplication & casing rules.
 */
export function formatScorecardInningLabels(
  rawLabels: Array<string | null | undefined>,
  match: Pick<LiveMatchItem, "teams" | "match_type">
): string[] {
  if (rawLabels.length === 0) return [];
  const teams = Array.isArray(match.teams) ? match.teams.filter((t) => typeof t === "string") : [];
  const isMultiDay = (match.match_type ?? "").trim().toLowerCase() === "test";
  const resolved = resolveInningTeamNames(rawLabels, teams);
  const allInningNums = resolved.map((r) => r.inningNum);
  return resolved.map((info, idx) =>
    formatInningDisplayLabel(info.teamLabel, info.inningNum, idx, allInningNums, isMultiDay)
  );
}

/**
 * Sort real matches: LIVE first, then UPCOMING, then COMPLETED (newest first within each group).
 */
export function sortRealMatches(items: LiveMatchItem[]): LiveMatchItem[] {
  return [...items].sort((a, b) => {
    const ra = STATUS_RANK[resolveDisplayStatus(a)] ?? 3;
    const rb = STATUS_RANK[resolveDisplayStatus(b)] ?? 3;
    if (ra !== rb) return ra - rb;

    const ta = a.start_time_gmt ? Date.parse(a.start_time_gmt) : Number.NaN;
    const tb = b.start_time_gmt ? Date.parse(b.start_time_gmt) : Number.NaN;
    const aValid = Number.isFinite(ta);
    const bValid = Number.isFinite(tb);
    if (aValid && bValid && ta !== tb) return tb - ta;
    if (aValid !== bValid) return aValid ? -1 : 1;

    return a.external_id.localeCompare(b.external_id);
  });
}

export function formatScheduledDate(iso: string | null): string | null {
  if (!iso) return null;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return null;
  try {
    return parsed.toLocaleString([], {
      month: "short",
      day: "numeric",
      year: parsed.getFullYear() !== new Date().getFullYear() ? "numeric" : undefined,
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return null;
  }
}

export function formatMatchType(matchType: string | null): string | null {
  if (!matchType) return null;
  const cleaned = matchType.trim();
  if (!cleaned) return null;
  return cleaned.toUpperCase();
}

export function findTeamShortName(match: Pick<LiveMatchItem, "team_info">, teamName: string): string {
  const info = match.team_info.find(
    (t) => t.name && t.name.trim().toLowerCase() === teamName.trim().toLowerCase()
  );
  if (info?.shortname?.trim()) return info.shortname.trim().toUpperCase();
  return teamName
    .trim()
    .split(/\s+/)
    .map((w) => w[0] ?? "")
    .join("")
    .slice(0, 4)
    .toUpperCase();
}

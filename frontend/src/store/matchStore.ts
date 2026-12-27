"use client";

import { create } from "zustand";

import type {
  AnalyticsUpdateSummary,
  BallEventPayload,
  ChatMessageItem,
  CommentaryItem,
  ConnectionState,
  InningsSummaryItem,
  LeaderboardEntry,
  MatchAnalyticsResponse,
  MatchDetail,
  PlayerStatsResponse,
  PredictionStatusResponse,
  WinProbabilityResponse,
} from "@/types/match";

export interface AskTurn {
  id: string;
  question: string;
  answer: string;
  grounded?: boolean;
  error?: boolean;
}

interface MatchStoreState {
  matchRef: string | null;
  match: MatchDetail | null;
  balls: BallEventPayload[];
  lastBallSeq: number;
  commentary: CommentaryItem[];
  inningsSummaries: InningsSummaryItem[];
  chatMessages: ChatMessageItem[];
  chatHasMore: boolean;
  chatNextBefore: number | null;
  leaderboard: LeaderboardEntry[];
  predictionStatus: PredictionStatusResponse | null;
  playerStats: PlayerStatsResponse | null;
  analytics: MatchAnalyticsResponse | null;
  liveAnalyticsSummary: AnalyticsUpdateSummary | null;
  winProbability: WinProbabilityResponse | null;
  askHistory: AskTurn[];
  connectionState: ConnectionState;

  resetForMatch: (matchRef: string) => void;
  setMatch: (match: MatchDetail) => void;
  mergeBalls: (incoming: BallEventPayload[]) => void;
  mergeCommentary: (incoming: CommentaryItem[]) => void;
  mergeInningsSummaries: (incoming: InningsSummaryItem[]) => void;
  setChatHistory: (messages: ChatMessageItem[], hasMore: boolean, nextBefore: number | null) => void;
  prependChatHistory: (messages: ChatMessageItem[], hasMore: boolean, nextBefore: number | null) => void;
  addChatMessage: (msg: ChatMessageItem) => void;
  setLeaderboard: (entries: LeaderboardEntry[]) => void;
  setPredictionStatus: (status: PredictionStatusResponse | null) => void;
  setPlayerStats: (stats: PlayerStatsResponse | null) => void;
  setAnalytics: (analytics: MatchAnalyticsResponse | null) => void;
  applyAnalyticsUpdate: (summary: AnalyticsUpdateSummary, winProb: WinProbabilityResponse) => void;
  setWinProbability: (wp: WinProbabilityResponse | null) => void;
  addAskTurn: (turn: AskTurn) => void;
  setConnectionState: (state: ConnectionState) => void;
}

function dedupeAndSortBalls(existing: BallEventPayload[], incoming: BallEventPayload[]): BallEventPayload[] {
  const map = new Map<number, BallEventPayload>();
  for (const b of existing) {
    map.set(b.seq, b);
  }
  for (const b of incoming) {
    if (typeof b.seq === "number" && Number.isFinite(b.seq)) {
      map.set(b.seq, b);
    }
  }
  return Array.from(map.values()).sort((a, b) => a.seq - b.seq);
}

function dedupeAndSortCommentary(existing: CommentaryItem[], incoming: CommentaryItem[]): CommentaryItem[] {
  const map = new Map<number, CommentaryItem>();
  for (const c of existing) {
    map.set(c.ball_event_id, c);
  }
  for (const c of incoming) {
    if (typeof c.ball_event_id === "number") {
      map.set(c.ball_event_id, c);
    }
  }
  return Array.from(map.values()).sort((a, b) => {
    if (a.sequence_number !== b.sequence_number) {
      return a.sequence_number - b.sequence_number;
    }
    return a.id - b.id;
  });
}

function dedupeAndSortChat(existing: ChatMessageItem[], incoming: ChatMessageItem[]): ChatMessageItem[] {
  const map = new Map<number, ChatMessageItem>();
  for (const m of existing) {
    map.set(m.id, m);
  }
  for (const m of incoming) {
    if (typeof m.id === "number") {
      map.set(m.id, m);
    }
  }
  return Array.from(map.values()).sort((a, b) => a.id - b.id);
}

export const useMatchStore = create<MatchStoreState>((set) => ({
  matchRef: null,
  match: null,
  balls: [],
  lastBallSeq: 0,
  commentary: [],
  inningsSummaries: [],
  chatMessages: [],
  chatHasMore: false,
  chatNextBefore: null,
  leaderboard: [],
  predictionStatus: null,
  playerStats: null,
  analytics: null,
  liveAnalyticsSummary: null,
  winProbability: null,
  askHistory: [],
  connectionState: "DISCONNECTED",

  resetForMatch: (matchRef) =>
    set({
      matchRef,
      match: null,
      balls: [],
      lastBallSeq: 0,
      commentary: [],
      inningsSummaries: [],
      chatMessages: [],
      chatHasMore: false,
      chatNextBefore: null,
      leaderboard: [],
      predictionStatus: null,
      playerStats: null,
      analytics: null,
      liveAnalyticsSummary: null,
      winProbability: null,
      askHistory: [],
      connectionState: "DISCONNECTED",
    }),

  setMatch: (match) => set({ match }),

  mergeBalls: (incoming) =>
    set((state) => {
      if (incoming.length === 0) {
        return state;
      }
      const merged = dedupeAndSortBalls(state.balls, incoming);
      const newestSeq = merged.length > 0 ? merged[merged.length - 1]!.seq : state.lastBallSeq;
      return {
        balls: merged,
        lastBallSeq: Math.max(state.lastBallSeq, newestSeq),
      };
    }),

  mergeCommentary: (incoming) =>
    set((state) => ({
      commentary: dedupeAndSortCommentary(state.commentary, incoming),
    })),

  mergeInningsSummaries: (incoming) =>
    set((state) => {
      if (incoming.length === 0) return state;
      const map = new Map<string, InningsSummaryItem>();
      for (const s of state.inningsSummaries) {
        map.set(`${s.match_id}:${s.innings}`, s);
      }
      for (const s of incoming) {
        if (s && typeof s.innings === "number") {
          map.set(`${s.match_id}:${s.innings}`, s);
        }
      }
      return {
        inningsSummaries: Array.from(map.values()).sort((a, b) => a.innings - b.innings),
      };
    }),

  setChatHistory: (messages, hasMore, nextBefore) =>
    set((state) => ({
      chatMessages: dedupeAndSortChat(state.chatMessages, messages),
      chatHasMore: hasMore,
      chatNextBefore: nextBefore,
    })),

  prependChatHistory: (messages, hasMore, nextBefore) =>
    set((state) => ({
      chatMessages: dedupeAndSortChat(messages, state.chatMessages),
      chatHasMore: hasMore,
      chatNextBefore: nextBefore,
    })),

  addChatMessage: (msg) =>
    set((state) => ({
      chatMessages: dedupeAndSortChat(state.chatMessages, [msg]),
    })),

  setLeaderboard: (entries) => set({ leaderboard: entries }),

  setPredictionStatus: (predictionStatus) => set({ predictionStatus }),

  setPlayerStats: (playerStats) => set({ playerStats }),

  setAnalytics: (analytics) => set({ analytics }),

  applyAnalyticsUpdate: (summary, winProbability) =>
    set({ liveAnalyticsSummary: summary, winProbability }),

  setWinProbability: (winProbability) => set({ winProbability }),

  addAskTurn: (turn) => set((state) => ({ askHistory: [...state.askHistory, turn] })),

  setConnectionState: (connectionState) => set({ connectionState }),
}));

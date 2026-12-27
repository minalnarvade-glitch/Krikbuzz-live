"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import type { BallEventPayload } from "@/types/match";

const PREF_KEY = "krikbuzz_wicket_notifications_enabled_v1";

export function useWicketNotifications(matchLabel: string, balls: BallEventPayload[]) {
  const [supported, setSupported] = useState(false);
  const [permission, setPermission] = useState<NotificationPermission>("default");
  const [enabled, setEnabled] = useState(false);
  const seenWicketsRef = useRef<Set<string>>(new Set());
  const primedRef = useRef(false);

  useEffect(() => {
    if (typeof window === "undefined") return;
    let active = true;
    queueMicrotask(() => {
      if (!active) return;
      const isSupported = "Notification" in window && typeof window.Notification === "function";
      setSupported(isSupported);
      if (!isSupported) return;
      setPermission(window.Notification.permission);
      try {
        const saved = window.localStorage.getItem(PREF_KEY) === "true";
        setEnabled(saved && window.Notification.permission === "granted");
      } catch {
        setEnabled(false);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  // Prime existing wickets on first load so historical wickets don't spam alerts.
  useEffect(() => {
    if (balls.length === 0) return;
    if (!primedRef.current) {
      for (const b of balls) {
        if (b.is_wicket) {
          seenWicketsRef.current.add(`${b.match_id}:${b.seq}`);
        }
      }
      primedRef.current = true;
      return;
    }

    if (!supported || !enabled || permission !== "granted") return;

    for (const b of balls) {
      if (!b.is_wicket) continue;
      const key = `${b.match_id}:${b.seq}`;
      if (seenWicketsRef.current.has(key)) continue;
      seenWicketsRef.current.add(key);

      try {
        const batter = b.batsman_name ?? "Batter";
        const bowler = b.bowler_name ?? "Bowler";
        new window.Notification(`WICKET! ${matchLabel}`, {
          body: `${batter} out (${b.dismissal_type ?? "wicket"}) b ${bowler} • ${b.score} (${b.overs} ov)`,
          tag: `krikbuzz-wicket-${key}`,
          icon: "/favicon.svg",
        });
      } catch {
        // ignore browser notification restrictions
      }
    }
  }, [balls, enabled, matchLabel, permission, supported]);

  const toggle = useCallback(async () => {
    if (!supported) return;
    if (enabled) {
      setEnabled(false);
      try {
        window.localStorage.setItem(PREF_KEY, "false");
      } catch {
        // ignore
      }
      return;
    }

    let nextPerm: NotificationPermission = window.Notification.permission;
    if (nextPerm === "default") {
      try {
        nextPerm = await window.Notification.requestPermission();
      } catch {
        nextPerm = "denied";
      }
    }
    setPermission(nextPerm);
    const shouldEnable = nextPerm === "granted";
    setEnabled(shouldEnable);
    try {
      window.localStorage.setItem(PREF_KEY, shouldEnable ? "true" : "false");
    } catch {
      // ignore
    }
  }, [enabled, supported]);

  return { supported, permission, enabled, toggle };
}

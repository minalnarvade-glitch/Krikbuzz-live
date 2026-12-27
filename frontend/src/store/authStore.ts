"use client";

import { create } from "zustand";

import type { UserPublic } from "@/types/api";

/**
 * Auth storage strategy (Phase 7):
 * The backend currently returns a stateless HS256 JWT in the JSON response body
 * and authenticates protected routes via `Authorization: Bearer <token>`.
 * We persist `{ token, user }` in browser `localStorage` so sessions survive reload.
 *
 * Security note: `localStorage` is NOT equivalent to `HttpOnly; Secure; SameSite` cookies
 * because JavaScript running on the origin can read it if an XSS vulnerability exists.
 * See `frontend/README.md` for the smallest safe backend change to upgrade to HttpOnly cookies.
 */
export const AUTH_STORAGE_KEY = "krikbuzz_auth_v1";

interface PersistedAuth {
  token: string;
  user: UserPublic;
}

interface AuthState {
  token: string | null;
  user: UserPublic | null;
  isAuthenticated: boolean;
  isHydrated: boolean;
  setAuth: (token: string, user: UserPublic) => void;
  setUser: (user: UserPublic) => void;
  clearAuth: () => void;
  hydrate: () => void;
}

function readStoredAuth(): PersistedAuth | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    const raw = window.localStorage.getItem(AUTH_STORAGE_KEY);
    if (!raw) {
      return null;
    }
    const parsed = JSON.parse(raw) as Partial<PersistedAuth>;
    if (
      typeof parsed.token === "string" &&
      parsed.token.length > 0 &&
      parsed.user &&
      typeof parsed.user.id === "number" &&
      typeof parsed.user.email === "string" &&
      typeof parsed.user.name === "string" &&
      typeof parsed.user.role === "string"
    ) {
      return { token: parsed.token, user: parsed.user };
    }
    window.localStorage.removeItem(AUTH_STORAGE_KEY);
    return null;
  } catch {
    try {
      window.localStorage.removeItem(AUTH_STORAGE_KEY);
    } catch {
      // ignore storage errors
    }
    return null;
  }
}

function writeStoredAuth(data: PersistedAuth | null): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    if (data) {
      window.localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(data));
    } else {
      window.localStorage.removeItem(AUTH_STORAGE_KEY);
    }
  } catch {
    // ignore storage quota/privacy mode errors
  }
}

export const useAuthStore = create<AuthState>((set, get) => ({
  token: null,
  user: null,
  isAuthenticated: false,
  isHydrated: false,

  setAuth: (token, user) => {
    writeStoredAuth({ token, user });
    set({
      token,
      user,
      isAuthenticated: true,
      isHydrated: true,
    });
  },

  setUser: (user) => {
    const currentToken = get().token;
    if (currentToken) {
      writeStoredAuth({ token: currentToken, user });
    }
    set({ user });
  },

  clearAuth: () => {
    writeStoredAuth(null);
    set({
      token: null,
      user: null,
      isAuthenticated: false,
      isHydrated: true,
    });
  },

  hydrate: () => {
    const stored = readStoredAuth();
    if (stored) {
      set({
        token: stored.token,
        user: stored.user,
        isAuthenticated: true,
        isHydrated: true,
      });
    } else {
      set({
        token: null,
        user: null,
        isAuthenticated: false,
        isHydrated: true,
      });
    }
  },
}));

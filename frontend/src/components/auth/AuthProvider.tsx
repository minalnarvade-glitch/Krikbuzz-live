"use client";

import { useEffect, type ReactNode } from "react";

import { ApiError } from "@/services/apiClient";
import { authService } from "@/services/authService";
import { useAuthStore } from "@/store/authStore";

export function AuthProvider({ children }: { children: ReactNode }) {
  const hydrate = useAuthStore((s) => s.hydrate);
  const clearAuth = useAuthStore((s) => s.clearAuth);
  const setUser = useAuthStore((s) => s.setUser);
  const isHydrated = useAuthStore((s) => s.isHydrated);
  const token = useAuthStore((s) => s.token);

  useEffect(() => {
    hydrate();
  }, [hydrate]);

  useEffect(() => {
    if (!isHydrated || !token) {
      return;
    }

    let cancelled = false;
    authService
      .me(token)
      .then((profile) => {
        if (!cancelled) {
          setUser(profile);
        }
      })
      .catch((err) => {
        if (!cancelled && err instanceof ApiError && err.status === 401) {
          clearAuth();
        }
      });

    return () => {
      cancelled = true;
    };
  }, [isHydrated, token, setUser, clearAuth]);

  return <>{children}</>;
}

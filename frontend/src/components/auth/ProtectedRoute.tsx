"use client";

import type { ReactNode } from "react";

import { LoadingState } from "@/components/ui/States";
import { useRequireAuth } from "@/hooks/useRequireAuth";

interface ProtectedRouteProps {
  children: ReactNode;
}

export function ProtectedRoute({ children }: ProtectedRouteProps) {
  const { isHydrated, isAuthenticated } = useRequireAuth("/login");

  if (!isHydrated) {
    return <LoadingState message="Restoring your session..." />;
  }

  if (!isAuthenticated) {
    return <LoadingState message="Redirecting to login..." />;
  }

  return <>{children}</>;
}

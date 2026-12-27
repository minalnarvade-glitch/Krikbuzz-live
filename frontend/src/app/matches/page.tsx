import type { Metadata } from "next";

import { ProtectedRoute } from "@/components/auth/ProtectedRoute";
import { MatchesView } from "@/components/matches/MatchesView";
import { PageContainer } from "@/components/ui/PageContainer";
import { APP_NAME } from "@/lib/config";

export const metadata: Metadata = {
  title: `Matches — ${APP_NAME}`,
};

export default function MatchesPage() {
  return (
    <PageContainer>
      <ProtectedRoute>
        <MatchesView />
      </ProtectedRoute>
    </PageContainer>
  );
}

import { ProtectedRoute } from "@/components/auth/ProtectedRoute";
import { MatchCentreView } from "@/components/match/MatchCentreView";
import { PageContainer } from "@/components/ui/PageContainer";

interface MatchCentrePageProps {
  params: Promise<{ id: string }>;
}

export default async function MatchCentrePage({ params }: MatchCentrePageProps) {
  const { id } = await params;
  const matchRef = decodeURIComponent(id);

  return (
    <PageContainer className="max-w-7xl">
      <ProtectedRoute>
        <MatchCentreView matchRef={matchRef} />
      </ProtectedRoute>
    </PageContainer>
  );
}

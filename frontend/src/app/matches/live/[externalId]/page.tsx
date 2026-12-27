import { ProtectedRoute } from "@/components/auth/ProtectedRoute";
import { RealMatchView } from "@/components/match/RealMatchView";
import { PageContainer } from "@/components/ui/PageContainer";

interface RealMatchPageProps {
  params: Promise<{ externalId: string }>;
}

export default async function RealMatchPage({ params }: RealMatchPageProps) {
  const { externalId } = await params;
  const decodedId = decodeURIComponent(externalId);

  return (
    <PageContainer className="max-w-6xl">
      <ProtectedRoute>
        <RealMatchView externalId={decodedId} />
      </ProtectedRoute>
    </PageContainer>
  );
}

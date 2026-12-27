import { Suspense } from "react";
import type { Metadata } from "next";

import { LoginForm } from "@/components/auth/LoginForm";
import { PageContainer } from "@/components/ui/PageContainer";
import { LoadingState } from "@/components/ui/States";
import { APP_NAME } from "@/lib/config";

export const metadata: Metadata = {
  title: `Log in — ${APP_NAME}`,
};

export default function LoginPage() {
  return (
    <PageContainer className="flex min-h-[calc(100vh-10rem)] items-center justify-center py-12">
      <Suspense fallback={<LoadingState message="Loading login form..." />}>
        <LoginForm />
      </Suspense>
    </PageContainer>
  );
}

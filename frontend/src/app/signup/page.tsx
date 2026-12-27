import type { Metadata } from "next";

import { SignupForm } from "@/components/auth/SignupForm";
import { PageContainer } from "@/components/ui/PageContainer";
import { APP_NAME } from "@/lib/config";

export const metadata: Metadata = {
  title: `Sign up — ${APP_NAME}`,
};

export default function SignupPage() {
  return (
    <PageContainer className="flex min-h-[calc(100vh-10rem)] items-center justify-center py-12">
      <SignupForm />
    </PageContainer>
  );
}

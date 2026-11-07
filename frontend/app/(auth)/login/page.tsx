import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthHeader } from "@/components/auth/auth-header";
import { LoginForm } from "@/components/auth/login-form";
import { LineSkeleton } from "@/components/shared/states";

export const metadata: Metadata = {
  title: "Sign in",
  description: "Sign in to UniBridge.",
};

export default function LoginPage() {
  return (
    <>
      <AuthHeader title="Welcome back" description="Sign in to pick up where you left off." />
      {/* The form reads `?next=` with useSearchParams, which must sit inside Suspense. */}
      <Suspense fallback={<LineSkeleton lines={4} />}>
        <LoginForm />
      </Suspense>
    </>
  );
}

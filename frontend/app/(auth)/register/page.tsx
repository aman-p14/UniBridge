import type { Metadata } from "next";
import { Suspense } from "react";

import { RegisterForm } from "@/components/auth/register-form";
import { LineSkeleton } from "@/components/shared/states";

export const metadata: Metadata = {
  title: "Create an account",
  description: "Join UniBridge to connect with prospective, current and former students.",
};

export default function RegisterPage() {
  return (
    // The form reads `?next=` with useSearchParams, which must sit inside Suspense.
    <Suspense fallback={<LineSkeleton lines={6} />}>
      <RegisterForm />
    </Suspense>
  );
}

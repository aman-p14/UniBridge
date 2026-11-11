"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";

import { Container } from "@/components/layout/container";
import { useMeAfterHydration } from "@/hooks/use-me";

/**
 * Public pages, for a signed-in member who left onboarding ("Finish later"): how to get back. App
 * pages need onboarding finished, so they send the member to /onboarding themselves.
 */
export function OnboardingReminder() {
  const { data: me } = useMeAfterHydration();
  if (!me || me.onboarding_completed) return null;
  return (
    <div className="border-b bg-card">
      <Container size="wide" className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5 text-sm">
        <p className="text-pretty">Finish setting up your profile to use your dashboard, ask questions and connect.</p>
        <Link href="/onboarding" className="inline-flex min-h-11 items-center gap-1 font-medium text-primary-ink underline-offset-4 hover:underline sm:min-h-0">
          Continue setting up <ArrowRight className="size-3.5" aria-hidden="true" />
        </Link>
      </Container>
    </div>
  );
}

import type { Metadata } from "next";

import { Container } from "@/components/layout/container";
import { OnboardingWizard } from "@/components/onboarding/onboarding-wizard";

export const metadata: Metadata = {
  title: "Set up your profile",
  robots: { index: false },
};

export default function OnboardingPage() {
  return (
    <Container size="narrow">
      <OnboardingWizard />
    </Container>
  );
}

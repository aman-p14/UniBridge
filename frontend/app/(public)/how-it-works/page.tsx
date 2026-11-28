import { KeyRound, Mail, ShieldCheck, Timer } from "lucide-react";
import type { Metadata } from "next";

import { Container } from "@/components/layout/container";
import { BadgeExample } from "@/components/marketing/badge-example";
import { Journey, JourneyNav } from "@/components/marketing/journey";
import { Section } from "@/components/marketing/section";
import { PrivacyRules, StartSection, TrustFootnote } from "@/components/marketing/sections";

export const metadata: Metadata = {
  title: "How it works",
  description: "How UniBridge connects prospective and current students: safely, privately and with verification that says exactly what it means.",
};

const VERIFICATION_STEPS = [
  { icon: KeyRound, title: "Add your school", body: "Choose your relationship: prospective, applied, admitted, current student or alum." },
  { icon: Mail, title: "Enter your school email", body: "We check it matches one of the school's accepted email domains, then send a 6-digit code and a link." },
  { icon: Timer, title: "Confirm within 30 minutes", body: "Enter the code or click the link while signed in. Codes are single-use and attempts are limited." },
  { icon: ShieldCheck, title: "Get a precise badge", body: "Your profile shows a badge like the example: the email’s domain and the month you confirmed it. It shows you receive email there, not that you’re enrolled or graduated. We keep only the domain, never the address." },
];

function VerificationSteps() {
  return (
    <div className="rounded-xl border bg-card p-5 shadow-xs sm:p-6">
      <h3 className="font-heading text-lg font-semibold text-balance">How school email verification works</h3>
      <ol role="list" className="mt-6 space-y-6">
        {VERIFICATION_STEPS.map((step, index) => (
          <li key={step.title} className="relative flex gap-4">
            {index < VERIFICATION_STEPS.length - 1 ? (
              <span className="absolute top-11 bottom-[-1.25rem] left-5 w-px bg-border" aria-hidden="true" />
            ) : null}
            <span className="relative flex size-10 shrink-0 items-center justify-center rounded-full bg-lavender text-primary-ink">
              <step.icon className="size-5" aria-hidden="true" />
            </span>
            <div className="space-y-1 pt-2">
              <h4 className="font-heading font-semibold">{step.title}</h4>
              <p className="text-sm text-pretty text-muted-foreground">{step.body}</p>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

export default function HowItWorksPage() {
  return (
    <>
      <section className="border-b bg-card py-10 sm:py-14">
        <Container className="space-y-5">
          <h1 className="max-w-3xl text-4xl font-bold tracking-tight text-balance sm:text-5xl">
            The right person, a useful conversation, on your terms
          </h1>
          <p className="max-w-2xl text-lg text-pretty text-muted-foreground">
            Prospective, current and former students find each other by university, major, course
            and path, with privacy and safety built in from the start.
          </p>
          <JourneyNav />
        </Container>
      </section>
      <section className="py-14 sm:py-20">
        <Container>
          <Journey />
        </Container>
      </section>
      {/* Verification and privacy together: what a badge shows, how it's earned, and the rules that protect you. */}
      <Section
        id="verification"
        tone="lavender"
        align="left"
        title="Verification that says exactly what it means"
        description="Not every college or university uses .edu addresses. Each school has its own list of accepted email domains, and badges always say what was verified."
      >
        <div className="grid gap-5 lg:grid-cols-2">
          <VerificationSteps />
          <BadgeExample />
        </div>
        <PrivacyRules columns className="mt-5" />
        <TrustFootnote className="mt-8 text-left text-foreground/80" />
      </Section>
      <StartSection />
    </>
  );
}

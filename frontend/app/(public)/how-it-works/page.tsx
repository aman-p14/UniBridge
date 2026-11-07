import { KeyRound, Mail, ShieldCheck, Timer } from "lucide-react";
import type { Metadata } from "next";

import { Container } from "@/components/layout/container";
import { Journey, JourneyNav } from "@/components/marketing/journey";
import { Section } from "@/components/marketing/section";
import { Faq, FinalCta, TrustFootnote, TrustPoints } from "@/components/marketing/sections";

export const metadata: Metadata = {
  title: "How it works",
  description: "How UniBridge connects prospective and current students: safely, privately and with verification that says exactly what it means.",
};

const VERIFICATION_STEPS = [
  { icon: KeyRound, title: "Add your university", body: "Choose your relationship: prospective, applied, admitted, current student or alum." },
  { icon: Mail, title: "Enter your university email", body: "We check it matches one of the university's accepted email domains, then send a 6-digit code and a link." },
  { icon: Timer, title: "Confirm within 30 minutes", body: "Enter the code or click the link while signed in. Codes are single-use and attempts are limited." },
  { icon: ShieldCheck, title: "Get a precise badge", body: "Your profile shows “Verified <domain> email · <month year>”. We keep only the domain, never the address." },
];

export default function HowItWorksPage() {
  return (
    <>
      <section className="border-b bg-sky/60 py-12 sm:py-14">
        <Container size="narrow" className="space-y-5 text-center">
          <p className="text-sm font-semibold text-primary-ink">How it works</p>
          <h1 className="text-4xl font-bold tracking-tight text-balance sm:text-5xl">
            The right person, a useful conversation, on your terms
          </h1>
          <p className="text-lg text-pretty text-muted-foreground">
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
      <Section
        id="verification"
        tone="lavender"
        eyebrow="Trust & verification"
        title="Verification that says exactly what it means"
        description="Not every university uses .edu addresses. Each university has its own list of accepted email domains, and badges always say what was verified."
      >
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
          <div className="rounded-xl border bg-card p-6 shadow-xs sm:p-7">
            <h3 className="font-heading text-lg font-semibold">How university email verification works</h3>
            <ol className="mt-6 space-y-6">
              {VERIFICATION_STEPS.map((step, index) => (
                <li key={step.title} className="relative flex gap-4">
                  {index < VERIFICATION_STEPS.length - 1 ? (
                    <span className="absolute top-11 bottom-[-1.25rem] left-5 w-px bg-border" aria-hidden="true" />
                  ) : null}
                  <span className="relative flex size-10 shrink-0 items-center justify-center rounded-full bg-lavender text-primary-ink">
                    <step.icon className="size-5" aria-hidden="true" />
                  </span>
                  <div className="space-y-1 pt-0.5">
                    <p className="text-xs font-semibold text-muted-foreground">Step {index + 1}</p>
                    <h4 className="font-heading font-semibold">{step.title}</h4>
                    <p className="text-sm text-muted-foreground">{step.body}</p>
                  </div>
                </li>
              ))}
            </ol>
            <p className="mt-6 border-t pt-5 text-sm text-muted-foreground">
              A university email shows you had access to that address at a point in time. It doesn’t
              permanently prove enrollment, so verifications expire after a year and can be renewed.
              Alumni badges keep their original date.
            </p>
          </div>
          <TrustPoints className="content-start lg:grid-cols-1" />
        </div>
        <TrustFootnote className="mt-8" />
      </Section>
      <Faq />
      <FinalCta />
    </>
  );
}

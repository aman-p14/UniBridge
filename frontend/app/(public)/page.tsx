import type { Metadata } from "next";

import { Hero, HERO_LEAD } from "@/components/marketing/hero";
import { QuestionsShowcase, StartSection, VerificationSection } from "@/components/marketing/sections";

// The search-result description follows the page's own lead, not the copy it replaced.
export const metadata: Metadata = { description: HERO_LEAD };

/**
 * Landing page, in four sections: search with the directory's real universities, real questions,
 * what verification does and doesn't show (with the privacy rules), then the FAQ and one place to
 * start. Live data streams in; nothing on the page is a mock-up, and the one example (the badge) is
 * labelled as one.
 */
export default function HomePage() {
  return (
    <>
      <Hero />
      <QuestionsShowcase />
      <VerificationSection />
      <StartSection id="start" />
    </>
  );
}

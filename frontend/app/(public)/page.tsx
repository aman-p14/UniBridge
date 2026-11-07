import { Hero } from "@/components/marketing/hero";
import {
  AudienceBenefits,
  Faq,
  FinalCta,
  HowItWorksSteps,
  QuestionsShowcase,
  StudentNetworking,
  TrustSection,
  UniversitiesShowcase,
} from "@/components/marketing/sections";

/**
 * Landing page: static content, a client-side university search island, and sections that stream
 * live directory data (universities, recent questions, social proof). Sample people and posts are
 * labelled as illustrative; real data is never replaced by samples when it exists.
 */
export default function HomePage() {
  return (
    <>
      <Hero />
      <UniversitiesShowcase />
      <HowItWorksSteps />
      <StudentNetworking />
      <QuestionsShowcase />
      <AudienceBenefits />
      <TrustSection />
      <Faq />
      <FinalCta />
    </>
  );
}

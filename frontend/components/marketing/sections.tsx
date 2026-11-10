import { ArrowRight, Flag, Lock, MessageCircle, ShieldCheck, UserPlus, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";

import { BadgeExample } from "@/components/marketing/badge-example";
import { MeetStudentsLink } from "@/components/marketing/meet-students-link";
import { StartActions, VerifyEmailLink } from "@/components/marketing/member-aware";
import { Section } from "@/components/marketing/section";
import { loadDirectory, noneAvailable } from "@/components/marketing/university-panel";
import { FirstQuestion } from "@/components/questions/first-question";
import { QuestionCard } from "@/components/questions/question-card";
import { GridSkeleton } from "@/components/shared/states";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import { Button } from "@/components/ui/button";
import { safeServerData, serverApi } from "@/lib/api/server";
import { cn } from "@/lib/utils";

/* ── What students are asking (real questions only; an invitation when there are none) ───── */

const QUESTIONS_SHOWN = 3;

/** Answered questions first (each group keeps the API's order), so the proof is a question that got an answer. */
export function answeredFirst<T extends { answer_count?: number | null }>(questions: T[]): T[] {
  const answered = (question: T) => ((question.answer_count ?? 0) > 0 ? 1 : 0);
  return [...questions].sort((a, b) => answered(b) - answered(a));
}

async function RecentQuestions() {
  const { data } = await safeServerData(
    serverApi.GET("/api/v1/questions", { params: { query: { limit: 12, sort: "activity" } } }),
  );
  if (!data) {
    return (
      <p className="rounded-xl border border-dashed bg-card p-6 text-center text-sm text-muted-foreground">
        Questions didn&apos;t load just now.{" "}
        <Link href="/questions" className="font-medium text-primary-ink hover:underline">
          Open Questions &amp; answers
        </Link>
        .
      </p>
    );
  }
  if (data.items.length === 0) {
    return (
      <FirstQuestion
        headingLevel={3}
        title="Be the first to ask"
        description="No one has asked a question yet. Ask about a university, a course or student life, and students who know the answer can help from their own experience."
        askHref="/questions/ask"
      />
    );
  }
  return (
    <ul className="grid gap-5 lg:grid-cols-3">
      {answeredFirst(data.items)
        .slice(0, QUESTIONS_SHOWN)
        .map((question) => (
          <li key={question.id}>
            <QuestionCard question={question} />
          </li>
        ))}
    </ul>
  );
}

export function QuestionsShowcase() {
  return (
    <Section
      id="questions"
      align="left"
      title="What students are asking"
      description="Real questions about universities, courses and student life, answered from students’ own experience. Answers aren’t official information, and every answer says so."
      action={
        <Button variant="outline" asChild>
          <Link href="/questions">
            Browse all questions <ArrowRight className="size-4" />
          </Link>
        </Button>
      }
    >
      <Suspense fallback={<GridSkeleton count={3} />}>
        <RecentQuestions />
      </Suspense>
    </Section>
  );
}

/* ── Verification and privacy ──────────────────────────────────────────────────────────── */

// Each rule is something the product enforces (privacy defaults, required request reasons, the
// 30-day decline cool-down, messaging only after acceptance, moderation).
const PRIVACY_RULES: { icon: LucideIcon; text: string; report?: boolean }[] = [
  { icon: Lock, text: "Profiles are private by default. You appear in student search only if you turn it on." },
  {
    icon: UserPlus,
    text: "Every connection request says why it was sent. Decline without explaining: they aren’t told, and can’t send you another request for 30 days.",
  },
  { icon: MessageCircle, text: "Messages open only after you accept a request." },
  { icon: Flag, text: "Block or report anyone, at any time. Moderators review reports.", report: true },
];

/** The privacy rules that make contacting someone safe, in one card. */
export function PrivacyRules({ className, columns = false }: { className?: string; columns?: boolean }) {
  return (
    <div className={cn("rounded-xl border bg-card p-5 shadow-xs sm:p-6", className)}>
      <h3 className="font-heading text-lg font-semibold">Before anyone can message you</h3>
      <ul className={cn("mt-4 grid gap-4 text-sm", columns && "lg:grid-cols-2 lg:gap-x-8")}>
        {PRIVACY_RULES.map(({ icon: Icon, text, report }) => (
          <li key={text} className="flex gap-3">
            <Icon className={cn("mt-0.5 size-4 shrink-0", report ? "text-coral-ink" : "text-primary-ink")} aria-hidden="true" />
            <span className="text-pretty">{text}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function TrustFootnote({ className }: { className?: string }) {
  return (
    <p className={cn("text-center text-sm text-muted-foreground", className)}>
      <ShieldCheck className="mr-1 inline size-4 text-primary-ink" aria-hidden="true" />
      Pilot members must be 18 or older. Read our{" "}
      <Link href="/privacy" className="font-medium text-primary-ink hover:underline">privacy notes</Link>{" "}
      and{" "}
      <Link href="/guidelines" className="font-medium text-primary-ink hover:underline">community guidelines</Link>.
    </p>
  );
}

const TEXT_LINK =
  "inline-flex min-h-11 items-center gap-1.5 font-medium text-primary-ink underline-offset-4 hover:underline sm:min-h-0";

/**
 * Where to go from here. "Find students to talk to" appears only when someone can actually be
 * contacted: while nobody is available, it would lead through sign-up to an empty search.
 */
export function VerificationActions({ studentsAvailable }: { studentsAvailable: boolean }) {
  return (
    <ul className="flex flex-col gap-x-6 sm:flex-row sm:flex-wrap sm:gap-y-2">
      {studentsAvailable ? (
        <li>
          <MeetStudentsLink className={TEXT_LINK}>
            Find students to talk to <ArrowRight className="size-4" aria-hidden="true" />
          </MeetStudentsLink>
        </li>
      ) : null}
      <li>
        <VerifyEmailLink className={TEXT_LINK}>
          Verify your university email <ArrowRight className="size-4" aria-hidden="true" />
        </VerifyEmailLink>
      </li>
      <li>
        <Link href="/how-it-works#verification" className={TEXT_LINK}>
          How verification works <ArrowRight className="size-4" aria-hidden="true" />
        </Link>
      </li>
    </ul>
  );
}

/** Reads the same directory load as the hero's panel (one request), so both always agree. */
async function LoadedVerificationActions() {
  const directory = await loadDirectory();
  return <VerificationActions studentsAvailable={directory ? !noneAvailable(directory.universities) : false} />;
}

/** The homepage's one tinted band: what a badge says, and the rules that protect you. */
export function VerificationSection() {
  return (
    // Not "verification": How it works owns that id (the footer links to it), and Next keeps a page
    // mounted after navigating away, so the same id on both would send the hash to the hidden one.
    <Section
      id="trust"
      tone="lavender"
      align="left"
      title="Verification that says exactly what it means"
      description="Students verify by confirming a code or link sent to their university email. Their badge then shows that email’s domain and the month it was confirmed, and nothing more."
    >
      {/* Each column keeps its own height; the actions sit under the rules they relate to. */}
      <div className="grid gap-5 lg:grid-cols-2 lg:items-start">
        <BadgeExample />
        <div className="space-y-5">
          <PrivacyRules />
          {/* Until the directory is known, show the actions that are true either way. */}
          <Suspense fallback={<VerificationActions studentsAvailable={false} />}>
            <LoadedVerificationActions />
          </Suspense>
          <TrustFootnote className="text-left text-foreground/80" />
        </div>
      </div>
    </Section>
  );
}

/* ── Questions, answered, and how to start ─────────────────────────────────────────────── */

// Questions the sections above don't already answer: messaging rules and the status of answers are
// stated where they apply (the verification band and the questions section), so they aren't repeated here.
const FAQS = [
  ["Is UniBridge affiliated with universities?", "No. UniBridge is an independent student community. Verification badges confirm a member had access to a university email address. They don't imply the university endorses anyone."],
  ["Who can see my profile?", "You choose: all members, only your verified university community, or only your connections. You appear in student search only if you turn discovery on, and each university affiliation can be public or private."],
  ["Do I need a university email?", "Not to join. Prospective students can use a personal email. Current students and alumni can verify a university email to earn a badge, and we never display that address."],
  ["What does it cost?", "UniBridge is free for students during the pilot. We will never sell personal data or monetize private conversations."],
];

/** The FAQ, then one place to act. Shared by the homepage and How it works. */
/** `id` must differ per page (How it works links to "#faq"; the homepage uses its own). */
export function StartSection({ id = "faq" }: { id?: string }) {
  return (
    <Section id={id} align="left" title="Questions, answered">
      <div className="max-w-3xl">
        <Accordion type="single" collapsible className="rounded-xl border bg-card px-5 shadow-xs">
          {FAQS.map(([question, answer]) => (
            <AccordionItem key={question} value={question}>
              <AccordionTrigger className="text-left text-base">{question}</AccordionTrigger>
              <AccordionContent className="text-muted-foreground">{answer}</AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
        <div className="mt-10 border-t pt-8">
          <StartActions />
        </div>
      </div>
    </Section>
  );
}

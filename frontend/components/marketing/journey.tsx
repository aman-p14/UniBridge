import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Compass,
  EyeOff,
  Flag,
  Landmark,
  Lightbulb,
  MapPin,
  MessageCircle,
  MessageSquare,
  MessagesSquare,
  MoreHorizontal,
  Search,
  SendHorizontal,
  SlidersHorizontal,
  UserCheck,
  UserPlus,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { SAMPLE_SELF_REPORTED, SAMPLE_VERIFIED } from "@/components/marketing/badge-example";
import { MeetStudentsLink } from "@/components/marketing/meet-students-link";
import { ExampleLabel } from "@/components/marketing/section";
import { CategoryBadge } from "@/components/questions/category-badge";
import { DemoCaption, VerificationBadge } from "@/components/shared/badges";
import { UserAvatar } from "@/components/shared/user-avatar";
import { FACT_SEPARATOR, MONOGRAM_TILE, universityFacts, VerifiedStudentCount } from "@/components/universities/university-card";
import { Button } from "@/components/ui/button";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

/*
 * Previews of the real interface, populated with sample people and numbers. Each one follows the
 * markup of the component it shows (university card, student card, conversation, question card) and
 * reuses its parts where they're static. They're decorative, so they're hidden from assistive
 * technology, contain nothing focusable, and link nowhere.
 */

const CARD = "rounded-xl border bg-card shadow-xs";
// Example times are shown as a Texas pilot member would see them, in one fixed zone, so the server
// (which renders this page) and every visitor agree whatever the machine's time zone is.
const EXAMPLE_TIME_ZONE = "America/Chicago";
const REQUEST_SENT = "2026-03-18T15:00:00Z";
const REPLY_SENT = "2026-03-18T19:12:00Z";
const THANKS_SENT = "2026-03-18T19:20:00Z";

function DiscoverPreview() {
  return (
    <div className="space-y-3">
      {/* Search matches a university's name, city or state, so the example searches a city. */}
      <div className="flex h-12 items-center gap-2 rounded-lg border border-input bg-card pr-1.5 pl-3.5 text-sm">
        <Search className="size-4 shrink-0 text-muted-foreground" />
        <span className="flex-1 truncate">Sample City</span>
        <span className="inline-flex h-8 items-center rounded-lg bg-primary px-3 font-medium text-primary-foreground">Search</span>
      </div>
      <div className={cn(CARD, "flex flex-col gap-3 p-5")}>
        <div className="flex items-start gap-3">
          <span className={cn(MONOGRAM_TILE, "size-10 rounded-lg text-xs")}>SSU</span>
          <div className="min-w-0">
            <p className="font-heading text-lg leading-snug font-semibold">Sample State University</p>
            <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1">
              <p className="flex items-center gap-1 text-sm text-muted-foreground">
                <MapPin className="size-3.5 shrink-0" /> Sample City, TX
              </p>
              <DemoCaption>Demo data</DemoCaption>
            </div>
          </div>
        </div>
        <p className="text-sm text-pretty text-muted-foreground">
          A public research university with engineering, business and science programs.
        </p>
        <div className="flex flex-col gap-3 border-t pt-3">
          <p className="text-sm tabular-nums">{universityFacts({ majors: 24, courses: 18, questions: 12 }).join(FACT_SEPARATOR)}</p>
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
            <VerifiedStudentCount count={3} />
            <span className="ml-auto inline-flex items-center gap-1 text-sm font-medium text-primary-ink">
              View university <ArrowRight className="size-3.5" />
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}

function ConnectPreview() {
  return (
    <div className={cn(CARD, "flex flex-col gap-3 p-5")}>
      <div className="flex items-start gap-3">
        <UserAvatar name="Alex R." seed="example-alex" size="md" />
        <div className="min-w-0 flex-1 space-y-0.5">
          <p className="font-heading text-lg leading-snug font-semibold">Alex R. (example)</p>
          <p className="text-sm text-pretty">Current student · Sample State · Computer Science · Third year</p>
        </div>
      </div>
      <div className="self-start">
        <VerificationBadge affiliation={SAMPLE_VERIFIED} inert />
      </div>
      <div className="space-y-1.5 rounded-lg bg-sky/70 p-3 text-sm">
        <p className="text-xs font-semibold text-primary-ink">2 things in common</p>
        <p className="flex gap-2 text-pretty">
          <Lightbulb className="mt-0.5 size-4 shrink-0 text-primary-ink" />
          Recommended because you both study Computer Science and share CS 2336.
        </p>
        <p>
          <span className="text-muted-foreground">Shared courses: </span>CS 2336
        </p>
      </div>
      <div className="mt-auto flex items-center justify-between gap-3 border-t pt-3">
        <span className="inline-flex items-center gap-1 text-sm font-medium text-primary-ink">
          View profile <ArrowRight className="size-3.5" />
        </span>
        <span className="inline-flex h-8 items-center gap-1.5 rounded-lg border bg-card px-2.5 text-sm font-medium">
          <UserPlus className="size-4" /> Connect
        </span>
      </div>
    </div>
  );
}

function ConversationPreview() {
  return (
    <div className={cn(CARD, "overflow-hidden")}>
      <div className="flex items-center gap-3 border-b px-4 py-2.5">
        <UserAvatar name="Alex R." seed="example-alex" size="sm" />
        <div className="min-w-0 flex-1">
          <p className="truncate font-heading text-base font-semibold">Alex R. (example)</p>
          <div className="mt-0.5 flex">
            <VerificationBadge affiliation={SAMPLE_VERIFIED} inert />
          </div>
        </div>
        {/* Block and report live in this menu, as in the real conversation header. */}
        <span className="flex size-8 shrink-0 items-center justify-center rounded-lg border bg-card">
          <MoreHorizontal className="size-4" />
        </span>
      </div>
      <div className="space-y-3 p-4">
        {/* The request note stays pinned at the top of the conversation. */}
        <div className="mx-auto max-w-md rounded-xl border bg-muted/40 px-4 py-3 text-sm">
          <p className="text-xs font-medium text-muted-foreground">
            You asked to connect with Alex R. · Ask a question · {formatDate(REQUEST_SENT, { dateStyle: "medium", timeZone: EXAMPLE_TIME_ZONE })}
          </p>
          <p className="mt-1.5 text-pretty">
            I&apos;m planning to transfer into CS at Sample State. Could I ask about the workload in CS 2336?
          </p>
        </div>
        <div className="space-y-2 text-sm">
          <div className="max-w-[85%]">
            <p className="inline-block rounded-xl rounded-bl-md bg-muted px-3.5 py-2">Happy to help. It&apos;s about 10 hours a week with the projects.</p>
            <p className="mt-0.5 px-1 text-[0.7rem] text-muted-foreground">{formatDate(REPLY_SENT, { hour: "numeric", minute: "2-digit", timeZone: EXAMPLE_TIME_ZONE })}</p>
          </div>
          <div className="ml-auto max-w-[85%] text-right">
            <p className="inline-block rounded-xl rounded-br-md bg-primary px-3.5 py-2 text-left text-primary-foreground">That helps a lot. Thank you!</p>
            <p className="mt-0.5 px-1 text-[0.7rem] text-muted-foreground">{formatDate(THANKS_SENT, { hour: "numeric", minute: "2-digit", timeZone: EXAMPLE_TIME_ZONE })}</p>
          </div>
        </div>
      </div>
      {/* The composer as it appears with nothing typed: send stays disabled until there's a message. */}
      <div className="border-t p-3">
        <div className="flex items-end gap-2">
          <div className="flex min-h-10 flex-1 items-center rounded-lg border border-input px-3 text-sm text-muted-foreground">Message Alex R.</div>
          <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground opacity-50">
            <SendHorizontal className="size-4" />
          </span>
        </div>
        <p className="mt-1.5 text-xs text-muted-foreground max-sm:hidden">Enter to send, Shift + Enter for a new line.</p>
      </div>
    </div>
  );
}

function QuestionPreview() {
  return (
    <div className={cn(CARD, "p-4 sm:p-5")}>
      <div className="flex items-start gap-2.5 text-sm">
        <UserAvatar name="Maya P." seed="example-maya" size="sm" />
        <p className="flex min-w-0 flex-1 flex-wrap items-center gap-x-1.5 gap-y-1 pt-1 text-muted-foreground">
          <span className="font-medium text-foreground">Maya P. (example)</span>
          <span>· Prospective at Sample State</span>
          <VerificationBadge affiliation={{ ...SAMPLE_SELF_REPORTED, relationship: "prospective" }} compact inert />
          <span>· 2 days ago</span>
        </p>
      </div>
      <p className="mt-3 font-heading text-base leading-snug font-semibold text-pretty sm:text-lg">
        Is CS 2336 manageable with a part-time job?
      </p>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <CategoryBadge category="courses" />
          <span className="inline-flex h-6 items-center gap-1.5 rounded-full border bg-background pr-2.5 pl-1 text-xs font-medium">
            <span className="flex size-4 items-center justify-center rounded-full bg-lavender text-primary-ink">
              <Landmark className="size-2.5" />
            </span>
            Sample State
          </span>
        </div>
        <span className="inline-flex items-center gap-1 rounded-full bg-lavender px-2.5 py-0.5 text-xs font-semibold text-primary-ink">
          <MessageSquare className="size-3.5" /> 2 answers
        </span>
      </div>
    </div>
  );
}

function CommunicatePreview() {
  return (
    <div className="space-y-3">
      <ConversationPreview />
      <QuestionPreview />
    </div>
  );
}

/* The journey */

type Step = {
  id: string;
  verb: string;
  title: string;
  body: string;
  points: { icon: LucideIcon; text: string }[];
  cta: ReactNode;
  preview: ReactNode;
};

const STEPS: Step[] = [
  {
    id: "discover",
    verb: "Discover",
    title: "Explore universities, and see where every fact comes from",
    body: "Every university page brings together facts labelled by source, majors and course listings, public questions, and the students who are there to help. Pages marked “Demo data” haven't been checked against official sources yet.",
    points: [
      { icon: Compass, text: "Facts labelled with their source" },
      { icon: BookOpen, text: "Majors and course pages" },
      { icon: MessagesSquare, text: "Questions answered by students" },
      { icon: UserCheck, text: "Verified students who opted in" },
    ],
    cta: (
      <Link href="/universities">
        Explore universities <ArrowRight />
      </Link>
    ),
    preview: <DiscoverPreview />,
  },
  {
    id: "connect",
    verb: "Connect",
    title: "Meet students who've been where you're going",
    body: "Find people by major, course and interests. Each suggestion shows what you have in common, or says plainly that nothing shared shows up yet, and each request says why it was sent, so people can decide quickly.",
    points: [
      { icon: SlidersHorizontal, text: "Search by major, course and interests" },
      { icon: Lightbulb, text: "A clear reason for every suggestion" },
      { icon: UserPlus, text: "Requests with context, declined freely" },
      { icon: EyeOff, text: "Discovery is opt-in" },
    ],
    // Student search needs an account: visitors go to sign-up first, not to a sign-in wall.
    cta: (
      <MeetStudentsLink>
        Meet students <ArrowRight />
      </MeetStudentsLink>
    ),
    preview: <ConnectPreview />,
  },
  {
    id: "communicate",
    verb: "Communicate",
    title: "Talk one-to-one, and learn in public",
    body: "Message once a request is accepted. Ask questions in public so the next student benefits too, and help the class after you when you're there.",
    points: [
      { icon: MessageCircle, text: "Messages only after you connect" },
      { icon: MessagesSquare, text: "Public Q&A anyone can learn from" },
      { icon: CheckCircle2, text: "Mark the answer that helped you" },
      { icon: Flag, text: "Block or report at any time" },
    ],
    cta: (
      <Link href="/questions">
        Browse questions <ArrowRight />
      </Link>
    ),
    preview: <CommunicatePreview />,
  },
];

const PAGE_LINKS: { href: string; label: string; step?: number }[] = [
  ...STEPS.map((step, index) => ({ href: `#${step.id}`, label: step.verb, step: index + 1 })),
  { href: "#verification", label: "Verification and privacy" },
  { href: "#faq", label: "FAQ" },
];

/** The page's contents, under the How it works heading. */
export function JourneyNav() {
  return (
    <nav aria-label="On this page">
      <ul className="flex flex-wrap gap-2">
        {PAGE_LINKS.map((link) => (
          <li key={link.href}>
            <a
              href={link.href}
              className="inline-flex h-11 items-center gap-2 rounded-lg border sm:h-9 bg-card px-3 text-sm font-medium transition-colors duration-150 hover:border-primary/40 hover:bg-lavender/60 hover:text-primary-ink focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none"
            >
              {link.step ? (
                <span className="flex size-5 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground" aria-hidden="true">
                  {link.step}
                </span>
              ) : null}
              {link.label}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/**
 * Discover → Connect → Communicate, each beside a labelled example of the real interface. The list
 * has role="list" because Safari drops list semantics from unstyled lists, and the order matters here.
 */
export function Journey() {
  return (
    <ol role="list" className="space-y-16 sm:space-y-20">
      {STEPS.map((step, index) => {
        const reverse = index % 2 === 1;
        return (
          <li key={step.id} id={step.id} className="grid scroll-mt-20 items-center gap-8 lg:grid-cols-2 lg:gap-14">
            <div className={cn("min-w-0 space-y-4", reverse && "lg:order-2")}>
              <h2 className="flex items-start gap-3 text-2xl font-bold tracking-tight text-balance sm:text-3xl">
                {/* Lavender, not action blue: the number isn't something to click. */}
                <span
                  className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-lavender text-sm font-semibold tracking-normal text-primary-ink sm:mt-1"
                  aria-hidden="true"
                >
                  {index + 1}
                </span>
                <span>
                  <span className="sr-only">Step {index + 1}:</span> {step.title}
                </span>
              </h2>
              <p className="text-pretty text-muted-foreground">{step.body}</p>
              <ul className="grid gap-x-5 gap-y-2.5 pt-1 sm:grid-cols-2">
                {step.points.map(({ icon: Icon, text }) => (
                  <li key={text} className="flex items-center gap-2.5 text-sm">
                    <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-lavender text-primary-ink">
                      <Icon className="size-3.5" aria-hidden="true" />
                    </span>
                    {text}
                  </li>
                ))}
              </ul>
              <div className="pt-2">
                <Button variant="outline" asChild>
                  {step.cta}
                </Button>
              </div>
            </div>
            <div className={cn("min-w-0", reverse && "lg:order-1")} aria-hidden="true">
              <ExampleLabel className="mb-3" />
              {step.preview}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

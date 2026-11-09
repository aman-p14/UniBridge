import {
  ArrowRight,
  BadgeCheck,
  BookOpen,
  CheckCircle2,
  Compass,
  EyeOff,
  Flag,
  Lightbulb,
  MapPin,
  MessageCircle,
  MessageSquare,
  MessagesSquare,
  Search,
  Send,
  SlidersHorizontal,
  UserCheck,
  UserPlus,
  Users,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { IllustrativeLabel } from "@/components/marketing/section";
import { CategoryBadge } from "@/components/questions/category-badge";
import { CampusIllustration } from "@/components/universities/campus-illustration";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/* Interface previews: real UI primitives with clearly fictional sample people and numbers. */

function PreviewCard({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("rounded-xl border bg-card p-4 shadow-sm", className)}>{children}</div>;
}

function SampleAvatar({ initials, className }: { initials: string; className: string }) {
  return (
    <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-full font-heading text-sm font-semibold", className)}>
      {initials}
    </span>
  );
}

function DiscoverPreview() {
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 rounded-lg border bg-card px-3 py-2.5 text-sm text-muted-foreground shadow-xs">
        <Search className="size-4" /> Computer science in Texas
      </div>
      <div className="overflow-hidden rounded-xl border bg-card shadow-sm">
        <div className="relative h-20 bg-sky">
          <CampusIllustration variant="dome" className="absolute inset-0 h-full w-full" />
        </div>
        <div className="relative space-y-3 px-4 pt-8 pb-4">
          <span className="absolute -top-6 left-4 flex size-12 items-center justify-center rounded-lg border bg-card font-heading text-sm font-bold text-primary-ink shadow-xs">
            SSU
          </span>
          <div>
            <p className="font-heading font-semibold">Sample State University</p>
            <p className="flex items-center gap-1 text-xs text-muted-foreground">
              <MapPin className="size-3" /> Sample City, TX
            </p>
          </div>
          <div className="grid grid-cols-3 divide-x rounded-lg border bg-background text-center">
            {[
              ["Majors", 24],
              ["Courses", 18],
              ["Q&A", 12],
            ].map(([label, value]) => (
              <div key={label} className="px-2 py-1.5">
                <p className="text-xs text-muted-foreground">{label}</p>
                <p className="font-heading font-semibold">{value}</p>
              </div>
            ))}
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-success/12 px-2.5 py-1 text-xs font-medium text-success">
            <Users className="size-3.5" /> 3 verified students ready to help
          </span>
        </div>
      </div>
    </div>
  );
}

function ConnectPreview() {
  return (
    <div className="space-y-3">
      <PreviewCard>
        <div className="flex items-center gap-3">
          <SampleAvatar initials="AR" className="bg-sky text-primary-ink" />
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold">Alex R. (sample)</p>
            <p className="truncate text-xs text-muted-foreground">Junior · Computer Science · SSU</p>
          </div>
          <span className="ml-auto hidden items-center gap-1 text-xs font-medium text-success sm:inline-flex">
            <BadgeCheck className="size-3.5" /> Verified email
          </span>
        </div>
        <div className="mt-3 rounded-lg bg-sky/70 p-3 text-sm">
          <p className="flex items-center gap-1.5 font-medium">
            <Lightbulb className="size-4 text-primary-ink" /> Why you might connect
          </p>
          <ul className="mt-1.5 space-y-1 text-muted-foreground">
            <li>Same major: Computer Science</li>
            <li>Took CS 2336, which you plan to take</li>
            <li>Shared interest: AI</li>
          </ul>
        </div>
      </PreviewCard>
      <PreviewCard>
        <p className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
          <UserPlus className="size-3.5" /> Request from Maya P. (sample)
        </p>
        <p className="mt-2 rounded-lg bg-muted px-3 py-2 text-sm">
          Hi Alex! I&apos;m planning to transfer into CS at SSU. Could I ask you about the workload?
        </p>
        <div className="mt-3 flex gap-2">
          <span className="inline-flex h-8 items-center rounded-lg bg-primary px-3 text-sm font-medium text-primary-foreground">Accept</span>
          <span className="inline-flex h-8 items-center rounded-lg border px-3 text-sm font-medium">Decline</span>
        </div>
      </PreviewCard>
    </div>
  );
}

function CommunicatePreview() {
  return (
    <div className="space-y-3">
      <PreviewCard>
        <div className="mb-3 flex items-center justify-between gap-2">
          <p className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
            <MessageCircle className="size-3.5" /> Maya and Alex · connected
          </p>
          <Badge variant="success">Request accepted</Badge>
        </div>
        <div className="space-y-2 text-sm">
          <p className="max-w-[85%] rounded-xl rounded-bl-sm bg-muted px-3 py-2">Thanks for accepting! How many hours a week does CS 2336 take?</p>
          <p className="ml-auto max-w-[85%] rounded-xl rounded-br-sm bg-primary px-3 py-2 text-primary-foreground">
            About 10 with the projects. Want my study plan?
          </p>
        </div>
        <div className="mt-3 flex items-center gap-2 rounded-lg border bg-background px-3 py-2 text-xs text-muted-foreground">
          <span className="flex-1">Write a message…</span>
          <Send className="size-3.5 text-primary-ink" />
        </div>
      </PreviewCard>
      <PreviewCard>
        <div className="flex flex-wrap items-center gap-2">
          <CategoryBadge category="courses" />
          <span className="text-xs text-muted-foreground">Sample State University</span>
        </div>
        <p className="mt-2 font-heading text-sm font-semibold">Is data structures manageable with a part-time job?</p>
        <div className="mt-2.5 flex flex-wrap items-center gap-3 text-xs">
          <span className="inline-flex items-center gap-1 rounded-full bg-lavender px-2.5 py-0.5 font-semibold text-primary-ink">
            <MessageSquare className="size-3.5" /> 2 answers
          </span>
          <span className="inline-flex items-center gap-1 font-medium text-success">
            <CheckCircle2 className="size-3.5" /> Accepted answer
          </span>
        </div>
      </PreviewCard>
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
  cta: { href: string; label: string };
  preview: ReactNode;
  tone: string;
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
    cta: { href: "/universities", label: "Explore universities" },
    preview: <DiscoverPreview />,
    tone: "bg-sky/70",
  },
  {
    id: "connect",
    verb: "Connect",
    title: "Meet students who've been where you're going",
    body: "Find people by major, course and interests. Each suggestion comes with a plain-language reason, and each request carries a note so people can decide quickly.",
    points: [
      { icon: SlidersHorizontal, text: "Search by major, course and interests" },
      { icon: Lightbulb, text: "A clear reason for every suggestion" },
      { icon: UserPlus, text: "Requests with context, declined freely" },
      { icon: EyeOff, text: "Discovery is opt-in" },
    ],
    cta: { href: "/students", label: "Meet students" },
    preview: <ConnectPreview />,
    tone: "bg-lavender",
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
    cta: { href: "/questions", label: "Browse questions" },
    preview: <CommunicatePreview />,
    tone: "bg-coral-soft/70",
  },
];

/** The journey links shown under the How it works heading. */
export function JourneyNav() {
  return (
    <nav aria-label="The UniBridge journey">
      <ol className="flex flex-wrap items-center justify-center gap-2">
        {STEPS.map((step, index) => (
          <li key={step.id} className="flex items-center gap-2">
            <a
              href={`#${step.id}`}
              className="inline-flex h-9 items-center gap-2 rounded-full border bg-card pr-4 pl-1.5 text-sm font-medium shadow-xs transition-colors hover:border-primary/40 hover:bg-lavender/60 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
            >
              <span className="flex size-6 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground">
                {index + 1}
              </span>
              {step.verb}
            </a>
            {index < STEPS.length - 1 ? <ArrowRight className="size-4 text-muted-foreground" aria-hidden="true" /> : null}
          </li>
        ))}
      </ol>
    </nav>
  );
}

/** Discover → Connect → Communicate, each with a preview of the real interface. */
export function Journey() {
  return (
    <ol className="space-y-16 sm:space-y-20">
      {STEPS.map((step, index) => {
        const reverse = index % 2 === 1;
        return (
          <li key={step.id} id={step.id} className="grid scroll-mt-20 items-center gap-8 lg:grid-cols-2 lg:gap-14">
            <div className={cn("min-w-0 space-y-4", reverse && "lg:order-2")}>
              <p className="flex items-center gap-2.5 text-sm font-semibold text-primary-ink">
                <span className="flex size-7 items-center justify-center rounded-full bg-primary text-xs text-primary-foreground">{index + 1}</span>
                {step.verb}
              </p>
              <h2 className="text-2xl font-bold tracking-tight text-balance sm:text-3xl">{step.title}</h2>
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
                  <Link href={step.cta.href}>
                    {step.cta.label} <ArrowRight />
                  </Link>
                </Button>
              </div>
            </div>
            <div className={cn("min-w-0", reverse && "lg:order-1")} aria-hidden="true">
              <div className={cn("rounded-2xl p-4 sm:p-6", step.tone)}>{step.preview}</div>
              <div className="mt-2.5 flex justify-end">
                <IllustrativeLabel />
              </div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

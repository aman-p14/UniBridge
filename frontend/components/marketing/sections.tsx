import {
  ArrowRight,
  BadgeCheck,
  BookOpen,
  Compass,
  EyeOff,
  Flag,
  GraduationCap,
  HandHeart,
  Lightbulb,
  Lock,
  MessageCircle,
  MessagesSquare,
  Search,
  ShieldCheck,
  UserPlus,
  Users,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";

import { Container } from "@/components/layout/container";
import { MeetStudentsLink } from "@/components/marketing/meet-students-link";
import { IllustrativeLabel, Section } from "@/components/marketing/section";
import { FirstQuestion } from "@/components/questions/first-question";
import { QuestionCard } from "@/components/questions/question-card";
import { GridSkeleton } from "@/components/shared/states";
import { UniversityCard } from "@/components/universities/university-card";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { safeServerData, serverApi } from "@/lib/api/server";
import type { UniversityCard as UniversityCardData } from "@/lib/api/types";
import { cn } from "@/lib/utils";

// Icon tiles cycle through the palette so sections aren't a single color.
const TILES = {
  blue: "bg-lavender text-primary-ink",
  sky: "bg-sky text-primary-ink",
  coral: "bg-coral-soft text-coral-ink",
} as const;

type Tone = keyof typeof TILES;

function IconTile({ icon: Icon, tone = "blue", className }: { icon: LucideIcon; tone?: Tone; className?: string }) {
  return (
    <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-lg", TILES[tone], className)}>
      <Icon className="size-5" aria-hidden="true" />
    </span>
  );
}

function Feature({ icon, title, body, tone }: { icon: LucideIcon; title: string; body: string; tone?: Tone }) {
  return (
    <div className="flex gap-4">
      <IconTile icon={icon} tone={tone} />
      <div className="space-y-1">
        <h3 className="font-heading font-semibold">{title}</h3>
        <p className="text-sm leading-relaxed text-muted-foreground">{body}</p>
      </div>
    </div>
  );
}

/* ── University discovery (real directory data) ─────────────────────────────────────────── */

const QUICK_FILTERS = [
  { href: "/universities?has_contributors=true", label: "Has verified students" },
  { href: "/universities?state=TX", label: "In Texas" },
  { href: "/universities?sort=contributors", label: "Most students to talk to" },
  { href: "/universities?sort=name", label: "A–Z" },
];

const FEATURED_COUNT = 6;

/** Most to show first: students to talk to, then questions, then courses (ties keep the API's order). */
function byContent(a: UniversityCardData, b: UniversityCardData): number {
  return (
    (b.verified_contributor_count ?? 0) - (a.verified_contributor_count ?? 0) ||
    (b.question_count ?? 0) - (a.question_count ?? 0) ||
    (b.course_count ?? 0) - (a.course_count ?? 0)
  );
}

async function FeaturedUniversities() {
  // The API sorts only by students to talk to; while nobody is verified that leaves every
  // university tied, so fetch a full page (the API's maximum) and rank by content here.
  const { data } = await safeServerData(
    serverApi.GET("/api/v1/universities", { params: { query: { limit: 100, sort: "contributors" } } }),
  );
  const items = [...(data?.items ?? [])].sort(byContent).slice(0, FEATURED_COUNT);
  if (items.length === 0) {
    return (
      <p className="rounded-xl border border-dashed bg-card p-6 text-center text-sm text-muted-foreground">
        The directory didn&apos;t load just now.{" "}
        <Link href="/universities" className="font-medium text-primary-ink hover:underline">
          Open the university directory
        </Link>
        .
      </p>
    );
  }
  return (
    <ul className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((university) => (
        <li key={university.id}>
          <UniversityCard university={university} headingLevel={3} />
        </li>
      ))}
    </ul>
  );
}

export function UniversitiesShowcase() {
  return (
    <Section
      id="universities"
      align="left"
      eyebrow="Explore universities"
      title="Find the right fit, and see where every fact comes from"
      description="Each university page has course listings, public Q&A and the students you can talk to, and labels the source of its facts. Pages marked “Demo data” haven't been checked against official sources yet."
      action={
        <Button variant="outline" asChild>
          <Link href="/universities">
            Browse all universities <ArrowRight className="size-4" />
          </Link>
        </Button>
      }
    >
      <nav aria-label="Quick university filters" className="mb-6">
        <ul className="flex flex-wrap gap-2">
          {QUICK_FILTERS.map((filter) => (
            <li key={filter.href}>
              <Link
                href={filter.href}
                className="inline-flex h-8 items-center rounded-full border bg-card px-3.5 text-sm font-medium shadow-xs transition-colors hover:border-primary/40 hover:bg-lavender/60 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
              >
                {filter.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <Suspense fallback={<GridSkeleton count={3} />}>
        <FeaturedUniversities />
      </Suspense>
    </Section>
  );
}

/* ── How it works: Discover → Connect → Communicate ─────────────────────────────────────── */

const STEPS: { icon: LucideIcon; verb: string; title: string; body: string; tone: Tone }[] = [
  { icon: Search, verb: "Discover", title: "Explore universities", body: "Browse university facts labelled by source, course listings and questions answered by students.", tone: "blue" },
  { icon: Users, verb: "Connect", title: "Meet the right students", body: "Find people by major, courses and interests, see why they're relevant, and send a request with context.", tone: "sky" },
  { icon: MessageCircle, verb: "Communicate", title: "Talk and build community", body: "Message once connected, ask and answer in public, and help the next class when you're there.", tone: "coral" },
];

export function HowItWorksSteps() {
  return (
    <Section
      id="how-it-works"
      tone="white"
      eyebrow="How it works"
      title="From curious to connected in three steps"
      description="UniBridge is built around one outcome: a useful, safe conversation with someone who knows the answer."
    >
      <ol className="grid gap-5 md:grid-cols-3">
        {STEPS.map((step, index) => (
          <li key={step.title} className="relative rounded-xl border bg-background p-6">
            <div className="flex items-center gap-3">
              <IconTile icon={step.icon} tone={step.tone} />
              <span className="text-sm font-semibold text-primary-ink">
                Step {index + 1} · {step.verb}
              </span>
            </div>
            <h3 className="mt-5 font-heading text-lg font-semibold">{step.title}</h3>
            <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{step.body}</p>
            {index < STEPS.length - 1 ? (
              <span
                className="absolute top-1/2 -right-[1.625rem] z-10 hidden size-8 -translate-y-1/2 items-center justify-center rounded-full border bg-card text-primary-ink shadow-xs md:flex"
                aria-hidden="true"
              >
                <ArrowRight className="size-4" />
              </span>
            ) : null}
          </li>
        ))}
      </ol>
      <p className="mt-8 text-center">
        <Link href="/how-it-works" className="inline-flex items-center gap-1 text-sm font-medium text-primary-ink underline-offset-4 hover:underline">
          See the whole journey <ArrowRight className="size-3.5" aria-hidden="true" />
        </Link>
      </p>
    </Section>
  );
}

/* ── Student networking (illustrative profiles) ─────────────────────────────────────────── */

const SAMPLE_STUDENTS = [
  { initials: "PS", name: "Priya S. (sample)", school: "Sample State University", major: "Computer Science", year: "Sophomore", interests: ["Cybersecurity", "Hackathons"], verified: true, banner: "bg-lavender", avatar: "bg-sky" },
  { initials: "JM", name: "Jordan M. (sample)", school: "Sample Tech", major: "Software Engineering", year: "Senior", interests: ["Mentoring", "Startups"], verified: true, banner: "bg-sky", avatar: "bg-lavender" },
  { initials: "SL", name: "Sam L. (sample)", school: "Sample State University", major: "Biology", year: "Prospective", interests: ["Pre-med", "Research"], verified: false, banner: "bg-coral-soft", avatar: "bg-lavender" },
];

function SampleProfileCard({ student }: { student: (typeof SAMPLE_STUDENTS)[number] }) {
  return (
    <div className="flex flex-col overflow-hidden rounded-xl border bg-card shadow-sm">
      <div className={cn("h-12", student.banner)} />
      <div className="flex flex-1 flex-col gap-3 px-4 pb-4">
        <span className={cn("-mt-6 flex size-12 items-center justify-center rounded-full border-2 border-card font-heading font-semibold text-primary-ink", student.avatar)}>
          {student.initials}
        </span>
        <div>
          <p className="font-heading font-semibold">{student.name}</p>
          <p className="text-sm text-muted-foreground">{student.school}</p>
          <p className="text-sm text-muted-foreground">
            {student.major} · {student.year}
          </p>
        </div>
        {student.verified ? (
          <Badge variant="success">
            <BadgeCheck /> Verified sample.edu email
          </Badge>
        ) : (
          <Badge variant="muted">Self-reported · Prospective</Badge>
        )}
        <div className="flex flex-wrap gap-1.5">
          {student.interests.map((interest, index) => (
            <Badge key={interest} variant={index === 0 ? "brand" : "sky"}>
              {interest}
            </Badge>
          ))}
        </div>
        <span className="mt-auto inline-flex h-8 items-center justify-center gap-1.5 rounded-lg border border-primary/40 text-sm font-medium text-primary-ink">
          <UserPlus className="size-4" /> Connect
        </span>
      </div>
    </div>
  );
}

const MATCH_REASONS = [
  ["Same major", "Majors are shared across universities, so intended and current majors match."],
  ["Relevant courses", "Students who took the courses you're taking or planning."],
  ["Shared interests", "From AI and research to music and fitness."],
  ["Similar journey", "Transfer paths, mentorship and academic year."],
];

export function StudentNetworking() {
  return (
    <Section
      id="students"
      eyebrow="Student networking"
      title="Meet students who've been where you're going"
      description="Recommendations come from what you share, with a plain-language reason. No black box, and no compatibility scores pretending to be science."
    >
      <div className="grid items-start gap-10 lg:grid-cols-[1fr_1.35fr]">
        <div className="space-y-6">
          <ul className="space-y-4">
            {MATCH_REASONS.map(([title, body]) => (
              <li key={title} className="flex gap-3">
                <Lightbulb className="mt-0.5 size-5 shrink-0 text-primary-ink" aria-hidden="true" />
                <span className="text-sm">
                  <span className="font-semibold">{title}.</span> <span className="text-muted-foreground">{body}</span>
                </span>
              </li>
            ))}
          </ul>
          <div className="grid gap-4 rounded-xl border bg-card p-5 shadow-xs">
            <Feature icon={UserPlus} title="Requests with context" body="Every request says why, so you can decide quickly. Decline freely; cool-downs stop repeat asks." />
            <Feature icon={MessageCircle} tone="sky" title="Messaging after acceptance" body="No unsolicited messages from strangers. Conversations open only when both people agree." />
            <Feature icon={EyeOff} tone="coral" title="Discovery is opt-in" body="You appear in student search only if you turn it on, and you choose who can see your profile." />
          </div>
          <Button asChild>
            <MeetStudentsLink>
              Meet students <ArrowRight className="size-4" />
            </MeetStudentsLink>
          </Button>
        </div>
        <div aria-hidden="true">
          <div className="grid gap-4 sm:grid-cols-3">
            {SAMPLE_STUDENTS.map((student) => (
              <SampleProfileCard key={student.initials} student={student} />
            ))}
          </div>
          <div className="mt-3 flex justify-end">
            <IllustrativeLabel />
          </div>
        </div>
      </div>
    </Section>
  );
}

/* ── Questions & conversations (real questions only; an invitation when there are none) ───── */

async function RecentQuestions() {
  const { data } = await safeServerData(
    serverApi.GET("/api/v1/questions", { params: { query: { limit: 3, sort: "activity" } } }),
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
      {data.items.map((question) => (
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
      tone="sky"
      align="left"
      eyebrow="Questions & answers"
      title="Ask in public, learn from everyone"
      description="Real questions about universities, courses and student life, answered by students from their own experience. Answers are personal experiences, not official information, and we say so on every answer."
      action={
        <Button variant="outline" asChild>
          <Link href="/questions">
            Browse questions <ArrowRight className="size-4" />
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

/* ── Before and after you enroll ───────────────────────────────────────────────────────── */

export function AudienceBenefits() {
  return (
    <Section
      eyebrow="Before and after you enroll"
      title="One account for your whole student journey"
      description="Start as a prospective student, keep your account when you enroll, and give back as an alum. You can be enrolled at one school while exploring another."
    >
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="rounded-xl border bg-card p-6 shadow-xs sm:p-7">
          <Badge variant="brand">Prospective students</Badge>
          <h3 className="mt-4 text-xl font-semibold">Make your decision with real context</h3>
          <div className="mt-6 grid gap-5">
            <Feature icon={Compass} title="See where every fact comes from" body="University information is labelled with its source, kept separate from student opinions." />
            <Feature icon={Users} tone="sky" title="Talk to current students" body="Find students in your intended major who opted in to help, including transfer and international students." />
            <Feature icon={MessagesSquare} tone="coral" title="Ask in public, learn from everyone" body="Questions and answers stay public so the next student benefits too." />
          </div>
        </div>
        <div className="rounded-xl border bg-card p-6 shadow-xs sm:p-7">
          <Badge variant="sky">Current students & alumni</Badge>
          <h3 className="mt-4 text-xl font-semibold">Find your people on campus</h3>
          <div className="mt-6 grid gap-5">
            <Feature icon={BookOpen} tone="sky" title="Classmates by course" body="Meet people taking the same courses for study groups and projects." />
            <Feature icon={GraduationCap} title="Collaborators and teammates" body="Match on skills, interests and goals: hackathons, research, side projects." />
            <Feature icon={HandHeart} tone="coral" title="Help the next class" body="Answer questions and mentor when you have time. Pause requests whenever you need." />
          </div>
        </div>
      </div>
    </Section>
  );
}

/* ── Trust, verification & privacy ─────────────────────────────────────────────────────── */

const TRUST_ITEMS: { icon: LucideIcon; title: string; body: string; tone: Tone }[] = [
  { icon: BadgeCheck, title: "What a badge means", body: "A badge means the member confirmed access to a university email at that domain, and when. It isn't an endorsement by the university.", tone: "blue" },
  { icon: EyeOff, title: "We never show your university email", body: "We keep only the domain and a one-way fingerprint, never the address itself.", tone: "sky" },
  { icon: Lock, title: "Private by default", body: "Profile visibility, per-affiliation privacy, course visibility and opt-in discovery are all yours to control.", tone: "blue" },
  { icon: Flag, title: "Block and report anytime", body: "Moderators review reports. For message reports you choose exactly which messages to share.", tone: "coral" },
];

export function TrustPoints({ className }: { className?: string }) {
  return (
    <div className={cn("grid gap-5 sm:grid-cols-2", className)}>
      {TRUST_ITEMS.map((item) => (
        <div key={item.title} className="rounded-xl border bg-card p-6 shadow-xs">
          <Feature icon={item.icon} tone={item.tone} title={item.title} body={item.body} />
        </div>
      ))}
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

export function TrustSection() {
  return (
    <Section
      id="trust"
      tone="lavender"
      eyebrow="Trust & safety"
      title="Verification that says exactly what it means"
      description="Students should be able to trust who they're talking to, and trust that their information stays theirs."
    >
      <TrustPoints />
      <TrustFootnote className="mt-8" />
    </Section>
  );
}

/* ── FAQ ───────────────────────────────────────────────────────────────────────────────── */

const FAQS = [
  ["Is UniBridge affiliated with universities?", "No. UniBridge is an independent student community. Verification badges confirm a member had access to a university email address. They don't imply the university endorses anyone."],
  ["Who can see my profile?", "You choose: all members, only your verified university community, or only your connections. You appear in student search only if you turn discovery on, and each university affiliation can be public or private."],
  ["Can strangers message me?", "No. Messages open only after you accept a connection request. You can pause requests, decline without explanation, block, and report."],
  ["Do I need a university email?", "Not to join. Prospective students can use a personal email. Current students and alumni can verify a university email to earn a badge, and we never display that address."],
  ["Are answers official information?", "No. Answers are personal experiences from students. Always confirm requirements, deadlines and costs with the university."],
  ["What does it cost?", "UniBridge is free for students during the pilot. We will never sell personal data or monetize private conversations."],
];

export function Faq() {
  return (
    <Section id="faq" eyebrow="FAQ" title="Questions, answered">
      <Accordion type="single" collapsible className="mx-auto max-w-3xl rounded-xl border bg-card px-5 shadow-xs">
        {FAQS.map(([question, answer]) => (
          <AccordionItem key={question} value={question}>
            <AccordionTrigger className="text-left text-base">{question}</AccordionTrigger>
            <AccordionContent className="text-muted-foreground">{answer}</AccordionContent>
          </AccordionItem>
        ))}
      </Accordion>
    </Section>
  );
}

/* ── Final call to action ──────────────────────────────────────────────────────────────── */

export function FinalCta() {
  return (
    <section className="py-16 sm:py-20">
      <Container>
        <div className="flex flex-col gap-8 rounded-2xl bg-primary px-6 py-12 text-primary-foreground sm:px-12 lg:flex-row lg:items-center lg:justify-between">
          <div className="max-w-2xl space-y-3">
            <h2 className="text-3xl font-bold tracking-tight text-balance sm:text-4xl">
              Your next great question deserves a real answer
            </h2>
            <p className="text-lg">
              Join UniBridge to explore universities and connect with students who’ve been where
              you’re going.
            </p>
          </div>
          <div className="flex shrink-0 flex-col gap-3 sm:flex-row">
            <Button size="xl" className="bg-card text-primary-ink shadow-none hover:bg-lavender" asChild>
              <Link href="/register">
                Create your free account <ArrowRight className="size-4" />
              </Link>
            </Button>
            <Button
              size="xl"
              variant="ghost"
              className="border border-primary-foreground/70 text-primary-foreground hover:bg-primary-hover hover:text-primary-foreground"
              asChild
            >
              <Link href="/universities">Browse universities</Link>
            </Button>
          </div>
        </div>
      </Container>
    </section>
  );
}

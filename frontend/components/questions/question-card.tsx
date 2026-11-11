import { CheckCircle2, Landmark, MessageSquare, ThumbsUp, UserRound } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { CategoryBadge } from "@/components/questions/category-badge";
import { DemoBadge, VerificationBadge } from "@/components/shared/badges";
import { RelativeTime } from "@/components/shared/relative-time";
import { UserAvatar } from "@/components/shared/user-avatar";
import { Badge } from "@/components/ui/badge";
import type { PublicAuthor, QuestionCard as QuestionCardData } from "@/lib/api/types";
import { label, RELATIONSHIP_LABELS } from "@/lib/labels";
import { cn } from "@/lib/utils";

/**
 * Who wrote a post. The name links to the profile only when the API says the viewer may open it
 * (never for signed-out visitors). Academic context appears only when the author shared it on
 * this post, and its badge says exactly what was verified ("Verified … email") or "Self-reported".
 * Lists use the short badge; question and answer pages pass `compact={false}` to show the domain
 * and date ("Verified utdallas.edu email · Mar 2026"), where readers decide whom to trust.
 */
export function AuthorLine({
  author,
  className,
  compact = true,
  lead,
  after,
}: {
  author: PublicAuthor | null | undefined;
  className?: string;
  compact?: boolean;
  /** Text before the name in the same item, e.g. "Asked by". */
  lead?: ReactNode;
  /** More metadata items after the author (each a single element), e.g. the date. */
  after?: ReactNode;
}) {
  const context = author && !author.masked ? author.academic_context : null;
  // The line already names the relationship, so an unverified one needs only "Self-reported".
  const full = !compact && Boolean(context?.verified && context.verified_domain);
  let name: ReactNode;
  if (!author) name = <span className="text-muted-foreground">Former member</span>;
  else if (author.masked) name = <span className="text-muted-foreground">{author.display_name}</span>;
  else if (author.id && author.profile_visible) {
    name = (
      <Link href={`/students/${author.id}`} className="font-medium text-foreground hover:text-primary-ink hover:underline">
        {author.display_name}
      </Link>
    );
  } else name = <span className="font-medium text-foreground">{author.display_name}</span>;
  return (
    <span className={cn("meta-line", className)}>
      <span className="meta-items">
        <span className="flex-wrap gap-y-1 [&>*+*]:ml-1.5">
          {lead ? <span>{lead}</span> : null}
          {name}
          {author?.is_demo && !author.masked ? <DemoBadge /> : null}
        </span>
        {context ? (
          <span className="flex-wrap gap-y-1 [&>*+*]:ml-1.5">
            <span className="text-muted-foreground">
              {label(RELATIONSHIP_LABELS, context.relationship)} at {context.university_short_name || context.university_name}
            </span>
            <VerificationBadge affiliation={context} compact={!full} />
          </span>
        ) : null}
        {after}
      </span>
    </span>
  );
}

/** Initials for a member; a neutral silhouette for former or hidden members, so no initials leak. */
export function AuthorAvatar({ author, size = "sm" }: { author: PublicAuthor | null | undefined; size?: "xs" | "sm" }) {
  if (!author || author.masked) {
    return (
      <span
        className={cn("flex shrink-0 items-center justify-center rounded-full bg-muted text-muted-foreground", size === "xs" ? "size-6" : "size-8")}
        aria-hidden="true"
      >
        <UserRound className={size === "xs" ? "size-3.5" : "size-4"} />
      </span>
    );
  }
  return (
    <span aria-hidden="true" className="shrink-0">
      <UserAvatar name={author.display_name} seed={author.id ?? author.display_name} size={size} />
    </span>
  );
}

export function StatusBadge({ status }: { status?: string | null }) {
  if (!status || status === "visible") return null;
  return <Badge variant="warning">{status === "removed" ? "Removed by moderators" : "Hidden by moderators"}</Badge>;
}

/**
 * A question in a list. The title is the link, stretched over the whole card so the card's hover
 * matches what a click does; the author and university links sit above it and stay separately
 * clickable. Counts never imply an answer is "correct".
 */
export function QuestionCard({
  question,
  showUniversity = true,
  headingLevel = 3,
  variant = "card",
}: {
  question: QuestionCardData;
  showUniversity?: boolean;
  headingLevel?: 2 | 3;
  /** `row`: one row of a list that shares a single surface (the Q&A directory). */
  variant?: "card" | "row";
}) {
  const Heading = headingLevel === 2 ? "h2" : "h3";
  const answers = question.answer_count ?? 0;
  const helpful = question.helpful_count ?? 0;
  const row = variant === "row";
  return (
    <article
      className={cn(
        "relative flex h-full flex-col p-4 sm:p-5",
        row
          ? "transition-colors duration-150 hover:bg-muted/50"
          : "rounded-xl border bg-card shadow-xs transition-[border-color,box-shadow] duration-200 hover:border-primary/30 hover:shadow-sm",
      )}
    >
      <div className="flex items-start gap-2.5 text-sm">
        <AuthorAvatar author={question.author} />
        {/* Links and the badge's tooltip trigger stay above the stretched title link. */}
        <p className="min-w-0 flex-1 pt-1 text-muted-foreground [&_[tabindex]]:relative [&_[tabindex]]:z-10 [&_a]:relative [&_a]:z-10">
          <AuthorLine
            author={question.author}
            lead={<span className="sr-only">Asked by</span>}
            after={<RelativeTime value={question.created_at} className="whitespace-nowrap" />}
          />
        </p>
        <StatusBadge status={question.status} />
      </div>
      <Heading className="mt-3 font-heading text-base leading-snug font-semibold text-pretty [overflow-wrap:anywhere] sm:text-lg">
        <Link
          href={`/questions/${question.id}`}
          className={cn(
            "after:absolute after:inset-0 after:content-[''] hover:text-primary-ink hover:underline focus-visible:outline-none focus-visible:after:ring-3 focus-visible:after:ring-ring/50",
            row ? "focus-visible:after:ring-inset" : "after:rounded-xl",
          )}
        >
          {question.title}
        </Link>
      </Heading>
      {question.excerpt ? (
        <p className="mt-1.5 line-clamp-2 text-sm text-muted-foreground [overflow-wrap:anywhere]">{question.excerpt}</p>
      ) : null}
      <div className={cn("mt-auto flex flex-wrap items-center justify-between gap-x-4 gap-y-3", row ? "pt-3" : "pt-4")}>
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <CategoryBadge category={question.category} />
          {showUniversity && question.university ? (
            <Link
              href={`/universities/${question.university.slug}`}
              className="relative z-10 inline-flex h-6 max-w-full items-center gap-1.5 rounded-full border bg-background pr-2.5 pl-1 text-xs font-medium text-foreground transition-colors hover:border-primary/40 hover:text-primary-ink"
            >
              <span className="flex size-4 shrink-0 items-center justify-center rounded-full bg-lavender text-primary-ink" aria-hidden="true">
                <Landmark className="size-2.5" />
              </span>
              <span className="truncate">{question.university.short_name || question.university.name}</span>
            </Link>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-sm text-muted-foreground">
          {answers === 0 ? (
            // Neutral, not an alarm: an unanswered question is an invitation, not an error.
            <span className="inline-flex items-center gap-1 rounded-full border border-dashed px-2.5 py-0.5 text-xs font-medium text-muted-foreground">
              <MessageSquare className="size-3.5" aria-hidden="true" />
              No answers yet
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 rounded-full bg-lavender px-2.5 py-0.5 text-xs font-semibold text-primary-ink">
              <MessageSquare className="size-3.5" aria-hidden="true" />
              {answers === 1 ? "1 answer" : `${answers} answers`}
            </span>
          )}
          {question.has_accepted_answer ? (
            <span className="inline-flex items-center gap-1 text-xs font-medium text-success">
              <CheckCircle2 className="size-3.5" aria-hidden="true" /> Accepted answer
            </span>
          ) : null}
          {helpful ? (
            <span className="inline-flex items-center gap-1 text-xs">
              <ThumbsUp className="size-3.5" aria-hidden="true" />
              {helpful === 1 ? "1 helpful vote" : `${helpful} helpful votes`}
            </span>
          ) : null}
        </div>
      </div>
    </article>
  );
}

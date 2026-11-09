import { MessageCircleQuestion, Plus } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { CategoryBadge } from "@/components/questions/category-badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

// Prompts, not posts: nothing here has an author, a date or a count, so it can't pass for activity.
const IDEAS = [
  { category: "courses", prompt: "How heavy are the first-year courses in your major?" },
  { category: "housing", prompt: "Where do most first-years live, and how did you choose?" },
  { category: "transfer", prompt: "Which community college credits transferred cleanly?" },
];

function ConversationArt() {
  return (
    <div className="relative mx-auto size-28 shrink-0 rounded-2xl bg-lavender" aria-hidden="true">
      <span className="absolute top-5 left-3.5 flex h-9 w-16 items-center justify-center rounded-xl rounded-bl-sm bg-card shadow-xs">
        <MessageCircleQuestion className="size-4.5 text-primary-ink" />
      </span>
      <span className="absolute right-3.5 bottom-5 flex h-9 w-16 items-center justify-center gap-1 rounded-xl rounded-br-sm bg-primary shadow-xs">
        <span className="size-1.5 rounded-full bg-primary-foreground/90" />
        <span className="size-1.5 rounded-full bg-primary-foreground/70" />
        <span className="size-1.5 rounded-full bg-primary-foreground/50" />
      </span>
    </div>
  );
}

/**
 * The empty state wherever no one has asked anything yet: an invitation to ask, and a few
 * question ideas (labelled as ideas) so a blank page doesn't feel like a dead end.
 */
export function FirstQuestion({
  title,
  description,
  askHref,
  secondary,
  headingLevel = 2,
  askVariant = "default",
  className,
}: {
  title: string;
  description: ReactNode;
  askHref: string;
  secondary?: ReactNode;
  headingLevel?: 2 | 3;
  /** "outline" where the page header already carries the primary Ask (university pages). */
  askVariant?: "default" | "outline";
  className?: string;
}) {
  const Heading = headingLevel === 3 ? "h3" : "h2";
  return (
    <div className={cn("overflow-hidden rounded-xl border bg-card shadow-xs", className)}>
      <div className="flex flex-col items-center gap-6 p-6 text-center sm:flex-row sm:p-8 sm:text-left">
        <ConversationArt />
        <div className="min-w-0 space-y-3">
          <Heading className="font-heading text-xl font-semibold text-balance">{title}</Heading>
          <p className="max-w-xl text-sm text-pretty text-muted-foreground">{description}</p>
          <div className="flex flex-wrap justify-center gap-2 pt-1 sm:justify-start">
            <Button variant={askVariant} asChild>
              <Link href={askHref}>
                <Plus /> Ask a question
              </Link>
            </Button>
            {secondary}
          </div>
        </div>
      </div>
      <div className="border-t bg-background px-6 py-5 sm:px-8">
        <p className="text-sm font-medium">Not sure where to start? A few question ideas:</p>
        <ul className="mt-3 grid gap-2.5 md:grid-cols-3">
          {IDEAS.map((idea) => (
            <li key={idea.category} className="flex flex-col items-start gap-2 rounded-lg border bg-card p-3.5">
              <CategoryBadge category={idea.category} />
              <span className="text-sm text-pretty">{idea.prompt}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

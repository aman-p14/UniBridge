"use client";

import { ArrowRight, Plus } from "lucide-react";
import Link from "next/link";

import { CategoryBadge } from "@/components/questions/category-badge";
import { FirstQuestion } from "@/components/questions/first-question";
import { QuestionCard } from "@/components/questions/question-card";
import { CardListSkeleton, ErrorState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { useQuestions } from "@/hooks/use-questions";
import type { UniversityDetail } from "@/lib/api/types";

/** The university page's Q&A section: recent questions, their categories, Ask and View all. */
export function UniversityQuestions({ university }: { university: UniversityDetail }) {
  const questions = useQuestions({ university: university.slug, limit: 5, sort: "newest" });
  const short = university.short_name || university.name;
  const listHref = `/questions?university=${encodeURIComponent(university.slug)}`;
  const askHref = `/questions/ask?university=${encodeURIComponent(university.slug)}`;
  const page = questions.data;
  const categories = [...new Set((page?.items ?? []).map((q) => q.category))];

  let body;
  if (questions.isLoading) body = <CardListSkeleton count={2} />;
  else if (questions.isError && !page) {
    body = <ErrorState error={questions.error} title="Questions didn't load" onRetry={() => void questions.refetch()} />;
  } else if (!page || page.items.length === 0) {
    body = (
      <FirstQuestion
        headingLevel={3}
        askVariant="outline" // the page header carries the primary Ask
        title={`No questions about ${short} yet`}
        description={`Be the first to ask. Students who know ${short} can answer from their own experience, and your question stays public so the next student benefits too.`}
        askHref={askHref}
      />
    );
  } else {
    body = (
      <div className="space-y-4">
        {categories.length > 1 ? (
          <ul className="flex flex-wrap gap-1.5" aria-label="Categories in recent questions">
            {categories.map((category) => (
              <li key={category}>
                <Link
                  href={`${listHref}&category=${category}`}
                  className="block rounded-full transition-shadow hover:ring-2 hover:ring-primary/30 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
                >
                  <CategoryBadge category={category} />
                </Link>
              </li>
            ))}
          </ul>
        ) : null}
        <ul className="space-y-3">
          {page.items.map((question) => (
            <li key={question.id}>
              <QuestionCard question={question} showUniversity={false} />
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap gap-2">
          {/* Outline: the page header already carries the primary Ask. */}
          <Button variant="outline" asChild>
            <Link href={askHref}>
              <Plus /> Ask a question
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href={listHref}>
              View all {page.total === 1 ? "1 question" : `${page.total} questions`} <ArrowRight />
            </Link>
          </Button>
        </div>
      </div>
    );
  }
  return (
    <section aria-labelledby="questions-heading" className="space-y-4">
      <div>
        <h2 id="questions-heading" className="text-xl font-semibold">
          Questions &amp; answers
        </h2>
        <p className="text-sm text-muted-foreground">
          Questions about {short}, answered by students from their own experience. Answers aren&apos;t official university
          information.
        </p>
      </div>
      {body}
    </section>
  );
}

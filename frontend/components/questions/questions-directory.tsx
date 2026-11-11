"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, BadgeCheck, CheckCircle2, Flag, HandHeart, Plus, Search, ThumbsUp } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useId, useState, useTransition, type FormEvent } from "react";

import { UniversityPicker, type UniversityOption } from "@/components/catalog/pickers";
import { Container } from "@/components/layout/container";
import { PageHeader } from "@/components/layout/page-header";
import { FirstQuestion } from "@/components/questions/first-question";
import { QuestionCard } from "@/components/questions/question-card";
import { Pagination } from "@/components/shared/pagination";
import { CardListSkeleton, EmptyState, ErrorState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useQuestions } from "@/hooks/use-questions";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import { QUESTION_CATEGORY_LABELS, QUESTION_SORT_LABELS } from "@/lib/labels";
import { cn } from "@/lib/utils";

const ALL = "all";
const MAX_OFFSET = 1000; // the API's cap

/** Filters live in the URL, so refresh, back/forward and shared links keep them. */
function useUrlFilters() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [pending, startTransition] = useTransition();
  function update(changes: Record<string, string | null>, { resetOffset = true } = {}) {
    const params = new URLSearchParams(searchParams.toString());
    for (const [key, value] of Object.entries(changes)) {
      if (value) params.set(key, value);
      else params.delete(key);
    }
    if (resetOffset) params.delete("offset");
    const query = params.toString();
    startTransition(() => router.replace(query ? `${pathname}?${query}` : pathname, { scroll: !resetOffset }));
  }
  return { searchParams, update, pending };
}

function SearchBox({ id, initial, onSearch }: { id: string; initial: string; onSearch: (text: string) => void }) {
  const [text, setText] = useState(initial);
  function submit(event: FormEvent) {
    event.preventDefault();
    onSearch(text);
  }
  return (
    <form onSubmit={submit} role="search" className="flex flex-col gap-2 sm:flex-row">
      <Label htmlFor={id} className="sr-only">
        Search questions
      </Label>
      <div className="relative flex-1">
        <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
        <Input
          id={id}
          type="search"
          value={text}
          maxLength={200}
          placeholder="Search questions, e.g. computer science workload"
          className="h-10 pl-9"
          onChange={(event) => setText(event.target.value)}
        />
      </div>
      <Button type="submit" size="lg">
        Search
      </Button>
    </form>
  );
}

export function QuestionsDirectory() {
  const id = useId();
  const { searchParams, update, pending } = useUrlFilters();
  const q = searchParams.get("q") ?? "";
  const university = searchParams.get("university") ?? "";
  const category = searchParams.get("category") ?? "";
  const sort = searchParams.get("sort") ?? "";
  const unanswered = searchParams.get("unanswered") === "true";
  const offset = Math.min(Number(searchParams.get("offset")) || 0, MAX_OFFSET);

  const selected = useQuery({
    queryKey: qk.universities.detail(university),
    enabled: Boolean(university),
    queryFn: () => unwrap(api.GET("/api/v1/universities/{slug}", { params: { path: { slug: university } } })),
  });
  const questions = useQuestions({ q, university, category, sort, unanswered, offset });

  function search(text: string) {
    const next = text.trim();
    // "Best match" needs words to match; without them, fall back to the default order.
    update({ q: next || null, sort: !next && sort === "relevant" ? null : sort || null });
  }

  const askHref = university ? `/questions/ask?university=${encodeURIComponent(university)}` : "/questions/ask";
  const filtered = Boolean(q || category || unanswered || university);
  const clearFilters = () => update({ q: null, university: null, category: null, sort: null, unanswered: null });
  const page = questions.data;
  let body;
  if (questions.isLoading) body = <CardListSkeleton count={4} />;
  else if (questions.isError && !page) {
    body = <ErrorState error={questions.error} title="Questions didn't load" onRetry={() => void questions.refetch()} />;
  } else if (!page || page.items.length === 0) {
    const universityName = selected.data ? selected.data.short_name || selected.data.name : null;
    if (!filtered || (university && !q && !category && !unanswered)) {
      body = (
        <FirstQuestion
          title={universityName ? `No questions about ${universityName} yet` : "No questions yet"}
          description="Questions about universities, courses and student life collect here. Ask the first one, and students who know the answer can help from their own experience."
          askHref={askHref}
        />
      );
    } else {
      body = (
        <EmptyState
          icon={Search}
          title="No questions match"
          description="Try other words, another category or all universities. Or ask it yourself: someone else is probably wondering too."
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Button variant="outline" onClick={clearFilters}>
                Clear filters
              </Button>
              <Button asChild>
                <Link href={askHref}>
                  <Plus /> Ask a question
                </Link>
              </Button>
            </div>
          }
        />
      );
    }
  } else {
    body = (
      <div className="space-y-4">
        <div className="flex min-h-7 flex-wrap items-center justify-between gap-2">
          <p className="text-sm font-medium text-muted-foreground" aria-live="polite">
            {page.total === 1 ? "1 question" : `${page.total} questions`}
          </p>
          {filtered ? (
            <Button variant="ghost" size="sm" onClick={clearFilters}>
              Clear filters
            </Button>
          ) : null}
        </div>
        {/* Rows in one surface: a scannable list, not a stack of separate cards. */}
        <ul
          className={cn(
            "divide-y overflow-hidden rounded-xl bg-card shadow-xs ring-1 ring-foreground/8 transition-opacity",
            (questions.isPlaceholderData || pending) && "opacity-60",
          )}
          aria-busy={questions.isFetching}
        >
          {page.items.map((question) => (
            <li key={question.id}>
              <QuestionCard question={question} showUniversity={!university} headingLevel={2} variant="row" />
            </li>
          ))}
        </ul>
        <Pagination
          total={page.total}
          limit={page.limit}
          offset={page.offset}
          maxOffset={MAX_OFFSET}
          onChange={(next) => update({ offset: next ? String(next) : null }, { resetOffset: false })}
        />
      </div>
    );
  }

  return (
    <Container className="py-8 sm:py-10">
      <PageHeader
        eyebrow="Community Q&A"
        title="Questions & answers"
        description="Real questions about universities, answered by students from their own experience. Answers aren't official university information."
        actions={
          <Button asChild>
            <Link href={askHref}>
              <Plus /> Ask a question
            </Link>
          </Button>
        }
      />
      <section aria-label="Filters" className="space-y-4 rounded-xl border bg-card p-4 shadow-xs sm:p-5">
        {/* Keyed by the URL's query, so back/forward resets the box to what's searched. */}
        <SearchBox key={q} id={`${id}-q`} initial={q} onSearch={search} />
        <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1fr)_auto] lg:items-end">
          <div className="col-span-2 min-w-0 space-y-1.5 lg:col-span-1">
            <Label htmlFor={`${id}-university`}>University</Label>
            <UniversityPicker
              id={`${id}-university`}
              ariaLabel="University"
              placeholder="All universities"
              clearable
              value={selected.data ? (selected.data as UniversityOption) : null}
              onChange={(next) => update({ university: next?.slug ?? null })}
            />
          </div>
          <div className="min-w-0 space-y-1.5">
            <Label htmlFor={`${id}-category`}>Category</Label>
            <Select value={category || ALL} onValueChange={(value) => update({ category: value === ALL ? null : value })}>
              <SelectTrigger id={`${id}-category`} className="h-9 w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>All categories</SelectItem>
                {Object.entries(QUESTION_CATEGORY_LABELS).map(([value, text]) => (
                  <SelectItem key={value} value={value}>
                    {text}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="min-w-0 space-y-1.5">
            <Label htmlFor={`${id}-sort`}>Sort by</Label>
            <Select value={sort || (q ? "relevant" : "newest")} onValueChange={(value) => update({ sort: value })}>
              <SelectTrigger id={`${id}-sort`} className="h-9 w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {Object.entries(QUESTION_SORT_LABELS)
                  .filter(([value]) => value !== "relevant" || q)
                  .map(([value, text]) => (
                    <SelectItem key={value} value={value}>
                      {text}
                    </SelectItem>
                  ))}
              </SelectContent>
            </Select>
          </div>
          <div className="col-span-2 flex h-9 items-center gap-2 lg:col-span-1">
            <Checkbox id={`${id}-unanswered`} checked={unanswered} onCheckedChange={(value) => update({ unanswered: value === true ? "true" : null })} />
            <Label htmlFor={`${id}-unanswered`} className="font-normal whitespace-nowrap">
              Unanswered only
            </Label>
          </div>
        </div>
      </section>
      <div className="mt-6 grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_17rem]">
        <section aria-label="Questions" className="min-w-0">
          {body}
        </section>
        <aside aria-label="About Q&A" className="space-y-4 lg:sticky lg:top-20 lg:self-start">
          <div className="rounded-xl border bg-lavender p-5">
            <span className="flex size-9 items-center justify-center rounded-lg bg-card text-primary-ink shadow-xs">
              <HandHeart className="size-4.5" aria-hidden="true" />
            </span>
            <h2 className="mt-3 font-heading font-semibold">Know your university?</h2>
            <p className="mt-1 text-sm text-pretty text-muted-foreground">
              A short answer from your own experience can save the next student hours of guessing.
            </p>
            <Button variant="outline" size="sm" className="mt-3" onClick={() => update({ unanswered: "true" })}>
              Answer an open question <ArrowRight />
            </Button>
          </div>
          <div className="rounded-xl border bg-card p-5 shadow-xs">
            <h2 className="font-heading font-semibold">How Q&amp;A works</h2>
            <ul className="mt-3 space-y-3 text-sm text-muted-foreground">
              <li className="flex gap-2.5">
                <BadgeCheck className="mt-0.5 size-4 shrink-0 text-primary-ink" aria-hidden="true" />
                Badges show what an author verified, such as a university email. Others are self-reported.
              </li>
              <li className="flex gap-2.5">
                <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" aria-hidden="true" />
                The person who asked can mark the answer that helped them most.
              </li>
              <li className="flex gap-2.5">
                <ThumbsUp className="mt-0.5 size-4 shrink-0 text-primary-ink" aria-hidden="true" />
                Helpful votes show what other members found useful.
              </li>
              <li className="flex gap-2.5">
                <Flag className="mt-0.5 size-4 shrink-0 text-coral-ink" aria-hidden="true" />
                <span>
                  Report anything that breaks the{" "}
                  <Link href="/guidelines" className="font-medium text-primary-ink hover:underline">
                    community guidelines
                  </Link>
                  .
                </span>
              </li>
            </ul>
          </div>
        </aside>
      </div>
    </Container>
  );
}

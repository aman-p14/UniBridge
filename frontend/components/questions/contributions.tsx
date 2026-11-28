"use client";

import { CheckCircle2 } from "lucide-react";
import Link from "next/link";

import { RelativeTime } from "@/components/shared/relative-time";
import { LineSkeleton } from "@/components/shared/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useContributions } from "@/hooks/use-questions";

/** Matches the profile's sections (same surface, same padding). */
const CARD = "[--card-spacing:--spacing(5)]";

/**
 * A member's public Q&A activity, as the viewer may see it (the API applies profile privacy,
 * blocks and moderation). Plain counts, no ranking. Hidden when there's nothing to show.
 */
export function ContributionsCard({ userId, name, own = false }: { userId: string; name: string; own?: boolean }) {
  const data = useContributions(userId);
  if (data.isLoading) {
    return (
      <Card className={CARD}>
        <CardContent className="pt-6">
          <LineSkeleton lines={3} />
        </CardContent>
      </Card>
    );
  }
  const c = data.data;
  if (!c || (c.questions === 0 && c.answers === 0)) {
    return own ? (
      <Card className={CARD}>
        <CardHeader>
          <CardTitle className="font-semibold">Questions &amp; answers</CardTitle>
          <CardDescription>
            Questions you ask and answers you write show up here. <Link href="/questions" className="font-medium text-primary-ink hover:underline">Browse questions</Link>.
          </CardDescription>
        </CardHeader>
      </Card>
    ) : null;
  }
  const stats = [
    [c.questions, c.questions === 1 ? "question" : "questions"],
    [c.answers, c.answers === 1 ? "answer" : "answers"],
    [c.accepted_answers, "accepted"],
    [c.helpful_votes, c.helpful_votes === 1 ? "helpful vote" : "helpful votes"],
  ] as const;
  return (
    <Card className={CARD}>
      <CardHeader>
        <CardTitle className="font-semibold">Questions &amp; answers</CardTitle>
        <CardDescription>{own ? "Your public contributions." : `${name}'s public contributions.`}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {stats.map(([value, text]) => (
            <div key={text}>
              <dt className="sr-only">{text}</dt>
              <dd>
                <span className="font-heading text-xl font-semibold tabular-nums">{value}</span>{" "}
                <span className="text-sm text-muted-foreground">{text}</span>
              </dd>
            </div>
          ))}
        </dl>
        {c.recent_questions && c.recent_questions.length > 0 ? (
          <div className="space-y-2">
            <h3 className="text-sm font-semibold">Recent questions</h3>
            <ul className="space-y-1.5">
              {c.recent_questions.map((q) => (
                <li key={q.id} className="text-sm">
                  <Link href={`/questions/${q.id}`} className="hover:text-primary-ink hover:underline [overflow-wrap:anywhere]">
                    {q.title}
                  </Link>
                  {/* Metadata on its own line; each "·" belongs to the item after it (.meta-items), so a
                      wrapped line never starts or ends on a separator. */}
                  <span className="meta-line text-muted-foreground">
                    <span className="meta-items">
                      {q.university ? <span>{q.university.short_name || q.university.name}</span> : null}
                      <RelativeTime value={q.created_at} className="whitespace-nowrap" />
                    </span>
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {c.recent_answers && c.recent_answers.length > 0 ? (
          <div className="space-y-2">
            <h3 className="text-sm font-semibold">Recent answers</h3>
            <ul className="space-y-1.5">
              {c.recent_answers.map((a) => (
                <li key={a.id} className="text-sm">
                  <Link href={`/questions/${a.question_id}#answer-${a.id}`} className="hover:text-primary-ink hover:underline [overflow-wrap:anywhere]">
                    {a.question_title}
                  </Link>
                  <span className="meta-line text-muted-foreground">
                    <span className="meta-items">
                      {a.is_accepted ? (
                        <span className="gap-0.5 text-success">
                          <CheckCircle2 className="size-3.5" aria-hidden="true" /> Accepted
                        </span>
                      ) : null}
                      <RelativeTime value={a.created_at} className="whitespace-nowrap" />
                    </span>
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

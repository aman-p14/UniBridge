"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Bookmark, GraduationCap, Lightbulb, Users } from "lucide-react";
import Link from "next/link";

import { NextSteps, WaitingOnYou } from "@/components/dashboard/next-steps";
import { Container } from "@/components/layout/container";
import { PageHeader } from "@/components/layout/page-header";
import { CardListSkeleton, EmptyState, ErrorState, LineSkeleton } from "@/components/shared/states";
import { MemberAccessError } from "@/components/students/member-access-gate";
import { StudentCard } from "@/components/students/student-card";
import { formatLocation } from "@/components/universities/university-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useMe } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { Me, MembershipOut } from "@/lib/api/types";
import { toastError } from "@/lib/forms";
import { label, RELATIONSHIP_LABELS, VERIFICATION_STATUS_LABELS } from "@/lib/labels";

const EXPERIENCED = new Set(["enrolled", "alumni"]);

function activeMembership(me: Me): MembershipOut | null {
  const memberships = me.memberships ?? [];
  return (
    memberships.find((m) => m.id === me.active_membership_id) ?? memberships.find((m) => m.is_primary) ?? memberships[0] ?? null
  );
}

/** Copy for the recommendations card, by the relationship of the active context. */
function recommendationCopy(active: MembershipOut | null) {
  const school = active ? active.university.short_name || active.university.name : null;
  if (!active || !school) {
    return { title: "Students you might want to meet", description: "Based on your majors, courses, interests and path." };
  }
  if (active.relationship === "enrolled") {
    return { title: `Suggested peers at ${school}`, description: "Classmates who share your major, courses or interests." };
  }
  if (active.relationship === "alumni") {
    return { title: `Students at ${school}`, description: "Members from your university who are open to connecting." };
  }
  return { title: `Students to ask at ${school}`, description: "Current students and alumni who opted in to help." };
}

function ContextSwitcher({ me, active }: { me: Me; active: MembershipOut | null }) {
  const queryClient = useQueryClient();
  const memberships = me.memberships ?? [];
  const change = useMutation({
    mutationFn: (membershipId: string) =>
      unwrap(api.PATCH("/api/v1/preferences", { body: { active_membership_id: membershipId } })),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: qk.me });
      void queryClient.invalidateQueries({ queryKey: qk.preferences });
      void queryClient.invalidateQueries({ queryKey: qk.students.all });
    },
    onError: (error) => toastError(error, "We couldn't switch your view."),
  });
  if (memberships.length < 2 || !active) return null;
  return (
    <div className="flex items-center gap-2">
      <label htmlFor="dashboard-context" className="text-sm text-muted-foreground">
        Viewing as
      </label>
      <Select value={active.id} onValueChange={(value) => change.mutate(value)} disabled={change.isPending}>
        <SelectTrigger id="dashboard-context" className="h-9 min-w-56">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {memberships.map((m) => (
            <SelectItem key={m.id} value={m.id}>
              {label(RELATIONSHIP_LABELS, m.relationship)} · {m.university.short_name || m.university.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

function Recommendations({ me, active }: { me: Me; active: MembershipOut | null }) {
  const params = { scope: active ? ("active" as const) : undefined, limit: 4 };
  const recommendations = useQuery({
    queryKey: qk.students.recommendations({ ...params, context: active?.id ?? null }),
    queryFn: () => unwrap(api.GET("/api/v1/students/recommendations", { params: { query: params } })),
    enabled: me.email_verified,
  });
  // Nobody to suggest at the active university: ask across all universities instead, and say so.
  const emptyHere = Boolean(active) && recommendations.isSuccess && recommendations.data.items.length === 0;
  const overall = useQuery({
    queryKey: qk.students.recommendations({ limit: 4, context: null }),
    queryFn: () => unwrap(api.GET("/api/v1/students/recommendations", { params: { query: { limit: 4 } } })),
    enabled: me.email_verified && emptyHere,
  });
  const copy = recommendationCopy(active);
  const school = active ? active.university.short_name || active.university.name : null;
  const shown = emptyHere ? overall.data : recommendations.data;
  const cards = shown?.items;
  let body;
  // "Confirm your email" (with its resend button) is the first next step, so it isn't repeated here.
  if (!me.email_verified) {
    body = (
      <p className="rounded-xl border border-dashed bg-card px-5 py-6 text-sm text-pretty text-muted-foreground">
        Suggestions appear here once your email is confirmed.
      </p>
    );
  }
  else if (recommendations.isLoading || (emptyHere && overall.isLoading)) body = <CardListSkeleton count={2} />;
  else if (recommendations.isError || (emptyHere && overall.isError)) {
    const failed = recommendations.isError ? recommendations : overall;
    body = <MemberAccessError error={failed.error} onRetry={() => void failed.refetch()} />;
  } else if (!cards || cards.length === 0) {
    body = (
      <EmptyState
        icon={Users}
        title="No suggestions yet"
        description="Suggestions come from members who chose to appear in student search and share your majors, courses or interests. Adding courses and interests to your profile widens them."
        action={
          <Button variant="outline" asChild>
            <Link href="/students?tab=search">Search all members</Link>
          </Button>
        }
      />
    );
  } else {
    body = (
      <div className="space-y-3">
        {emptyHere ? (
          <p className="text-sm text-pretty text-muted-foreground">
            No suggestions at {school} yet, so these are from all universities.
          </p>
        ) : null}
        <ul className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {cards.map((card) => (
            <li key={card.user.id}>
              <StudentCard card={card} recommendation={{ scope: shown?.scope, universities: shown?.universities }} />
            </li>
          ))}
        </ul>
      </div>
    );
  }
  return (
    <section aria-labelledby="recommendations-heading" className="space-y-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 id="recommendations-heading" className="flex items-center gap-2 text-xl font-semibold">
            <Lightbulb className="size-5 text-primary-ink" aria-hidden="true" /> {copy.title}
          </h2>
          <p className="text-sm text-muted-foreground">{copy.description}</p>
        </div>
        {me.email_verified ? (
          <Button variant="ghost" size="sm" asChild>
            <Link href="/students">
              See more <ArrowRight />
            </Link>
          </Button>
        ) : null}
      </div>
      {body}
    </section>
  );
}

function ProfileCompletionCard() {
  const profile = useQuery({
    queryKey: qk.profile.me,
    queryFn: () => unwrap(api.GET("/api/v1/profiles/me")),
  });
  if (profile.isLoading) {
    return (
      <Card>
        <CardContent>
          <LineSkeleton lines={4} />
        </CardContent>
      </Card>
    );
  }
  if (profile.isError || !profile.data) {
    return <ErrorState error={profile.error} onRetry={() => void profile.refetch()} />;
  }
  const { completion } = profile.data;
  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle>Your profile</CardTitle>
          <CardDescription>{completion.percent}% complete</CardDescription>
          <CardAction>
            <Button variant="outline" size="sm" asChild>
              <Link href="/profile/edit">Edit</Link>
            </Button>
          </CardAction>
        </CardHeader>
        <CardContent className="space-y-4">
          <Progress value={completion.percent} aria-label="Profile completion" />
          {/* What's missing is a next step (left); this card only shows how far along the profile is. */}
          {completion.missing.length === 0 ? (
            <p className="text-sm text-muted-foreground">Nice work. Your profile has everything people look for.</p>
          ) : null}
        </CardContent>
      </Card>
    </>
  );
}

function UniversitiesCard({ me }: { me: Me }) {
  const memberships = me.memberships ?? [];
  return (
    <Card>
      <CardHeader>
        <CardTitle>Your universities</CardTitle>
        <CardAction>
          <Button variant="outline" size="sm" asChild>
            <Link href="/settings/affiliations">Manage</Link>
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent>
        {memberships.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            Add the university you attend or are considering to get better suggestions.
          </p>
        ) : (
          <ul className="space-y-3">
            {memberships.map((m) => {
              const unverified = EXPERIENCED.has(m.relationship) && m.verification_status !== "verified";
              return (
                <li key={m.id} className="space-y-1">
                  <Link href={`/universities/${m.university.slug}`} className="font-medium hover:text-primary-ink hover:underline">
                    {m.university.name}
                  </Link>
                  <div className="flex flex-wrap items-center gap-1.5 text-xs">
                    <Badge variant="secondary">{label(RELATIONSHIP_LABELS, m.relationship)}</Badge>
                    {m.verification_status === "verified" ? (
                      <Badge variant="success">Verified {m.verified_domain} email</Badge>
                    ) : unverified ? (
                      // The action is a next step; here it's just the status.
                      <span className="text-muted-foreground">{m.verification_status === "expired" ? "Verification expired" : "Not verified"}</span>
                    ) : (
                      <span className="text-muted-foreground">{label(VERIFICATION_STATUS_LABELS, m.verification_status)}</span>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function SavedUniversitiesCard() {
  const params = { limit: 4 };
  const saved = useQuery({
    queryKey: [...qk.saved.universities, params],
    queryFn: () => unwrap(api.GET("/api/v1/saved/universities", { params: { query: params } })),
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Bookmark className="size-4" aria-hidden="true" /> Saved universities
        </CardTitle>
        <CardAction>
          <Button variant="ghost" size="sm" asChild>
            <Link href="/saved">All saved</Link>
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent>
        {saved.isLoading ? (
          <LineSkeleton lines={3} />
        ) : saved.isError ? (
          <p className="text-sm text-destructive">Saved universities didn’t load.</p>
        ) : !saved.data || saved.data.items.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            Save universities while you explore to keep them here.{" "}
            <Link href="/universities" className="font-medium text-primary-ink hover:underline">
              Explore universities
            </Link>
          </p>
        ) : (
          <ul className="space-y-3">
            {saved.data.items.map((university) => (
              <li key={university.id} className="flex items-start gap-3">
                <GraduationCap className="mt-0.5 size-4 shrink-0 text-primary-ink" aria-hidden="true" />
                <div className="min-w-0">
                  <Link href={`/universities/${university.slug}`} className="font-medium hover:text-primary-ink hover:underline">
                    {university.name}
                  </Link>
                  <p className="text-xs text-muted-foreground">{formatLocation(university)}</p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

export function DashboardView() {
  const { data: me } = useMe();
  const profile = useQuery({
    queryKey: qk.profile.me,
    queryFn: () => unwrap(api.GET("/api/v1/profiles/me")),
    enabled: Boolean(me),
  });
  if (!me) return null; // AuthGuard renders a skeleton until `me` is known.
  const active = activeMembership(me);
  const firstName = me.display_name.split(/\s+/)[0] ?? me.display_name;
  return (
    <Container className="py-8 sm:py-10">
      <PageHeader
        title={`Welcome, ${firstName}`}
        description={
          active
            ? `${label(RELATIONSHIP_LABELS, active.relationship)} · ${active.university.name}`
            : "Your next steps, people to meet and universities in one place."
        }
        actions={<ContextSwitcher me={me} active={active} />}
      />
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
        {/* What to do first: steps from this account's own state, then anything waiting on the member. */}
        <div className="min-w-0 space-y-8">
          <NextSteps me={me} profile={profile.data ?? null} />
          <WaitingOnYou me={me} />
          <Recommendations me={me} active={active} />
        </div>
        <aside className="space-y-6">
          <ProfileCompletionCard />
          <UniversitiesCard me={me} />
          <SavedUniversitiesCard />
        </aside>
      </div>
    </Container>
  );
}

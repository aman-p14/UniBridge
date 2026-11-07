"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Bookmark, EyeOff, GraduationCap, Lightbulb, MailWarning, Users } from "lucide-react";
import Link from "next/link";

import { ResendVerificationButton } from "@/components/auth/resend-verification-button";
import { Container } from "@/components/layout/container";
import { PageHeader } from "@/components/layout/page-header";
import { CardListSkeleton, EmptyState, ErrorState, LineSkeleton } from "@/components/shared/states";
import { MemberAccessError, VerifyEmailPrompt } from "@/components/students/member-access-gate";
import { StudentCard } from "@/components/students/student-card";
import { formatLocation } from "@/components/universities/university-card";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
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
  const copy = recommendationCopy(active);
  let body;
  if (!me.email_verified) body = <VerifyEmailPrompt />;
  else if (recommendations.isLoading) body = <CardListSkeleton count={2} />;
  else if (recommendations.isError) {
    body = <MemberAccessError error={recommendations.error} onRetry={() => void recommendations.refetch()} />;
  } else if (!recommendations.data || recommendations.data.items.length === 0) {
    body = (
      <EmptyState
        icon={Users}
        title="No suggestions yet"
        description="Suggestions appear as more members join and opt in to discovery. Adding interests and courses to your profile helps too."
        action={
          <Button variant="outline" asChild>
            <Link href="/students?tab=search">Search all members</Link>
          </Button>
        }
      />
    );
  } else {
    body = (
      <ul className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {recommendations.data.items.map((card) => (
          <li key={card.user.id}>
            <StudentCard card={card} />
          </li>
        ))}
      </ul>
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
  const { completion, preferences } = profile.data;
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
          {completion.missing.length > 0 ? (
            <ul className="space-y-2.5">
              {completion.missing.slice(0, 4).map((item) => (
                <li key={item.key} className="text-sm">
                  <span className="font-medium">{item.label}</span>
                  <span className="block text-muted-foreground">{item.hint}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">Nice work. Your profile has everything people look for.</p>
          )}
        </CardContent>
      </Card>
      {!preferences.discoverable ? (
        <Alert>
          <EyeOff aria-hidden="true" />
          <AlertTitle>You’re hidden from search</AlertTitle>
          <AlertDescription>
            Other members can’t find you in search or recommendations.{" "}
            <Link href="/settings/privacy">Change in privacy settings</Link>.
          </AlertDescription>
        </Alert>
      ) : null}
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
                      <Link href="/settings/affiliations" className="font-medium text-primary-ink hover:underline">
                        {m.verification_status === "expired" ? "Renew verification" : "Verify your university email"}
                      </Link>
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
  if (!me) return null; // AuthGuard renders a skeleton until `me` is known.
  const active = activeMembership(me);
  const firstName = me.display_name.split(/\s+/)[0] ?? me.display_name;
  return (
    <Container className="py-8 sm:py-10">
      <PageHeader
        eyebrow={active ? `${label(RELATIONSHIP_LABELS, active.relationship)} · ${active.university.name}` : "Dashboard"}
        title={`Welcome, ${firstName}`}
        description="Your universities, suggested people and next steps in one place."
        actions={<ContextSwitcher me={me} active={active} />}
      />
      {!me.email_verified ? (
        <Alert className="mb-8">
          <MailWarning aria-hidden="true" />
          <AlertTitle>Confirm your email to unlock UniBridge</AlertTitle>
          <AlertDescription>
            <p>
              We sent a link to {me.email}. Until you confirm it, you can explore universities and edit your profile,
              but not browse members.
            </p>
            <ResendVerificationButton email={me.email} size="sm" className="mt-2" />
          </AlertDescription>
        </Alert>
      ) : null}
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0">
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

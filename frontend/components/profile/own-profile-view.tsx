"use client";

import { useQuery } from "@tanstack/react-query";
import { Eye, EyeOff, Pencil } from "lucide-react";
import Link from "next/link";

import { Container } from "@/components/layout/container";
import { PageHeader } from "@/components/layout/page-header";
import { ProfileSections } from "@/components/profile/profile-sections";
import { ContributionsCard } from "@/components/questions/contributions";
import { VerificationBadge, type AffiliationLike } from "@/components/shared/badges";
import { CardListSkeleton, ErrorState } from "@/components/shared/states";
import { UserAvatar } from "@/components/shared/user-avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { useMe } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { MembershipOut } from "@/lib/api/types";
import { label, RELATIONSHIP_LABELS, VISIBILITY_LABELS } from "@/lib/labels";

/** My membership in the shape the public badge uses (owner view includes expired evidence). */
export function membershipBadge(m: MembershipOut): AffiliationLike {
  return {
    university_name: m.university.name,
    university_short_name: m.university.short_name,
    relationship: m.relationship,
    verified: m.verification_status !== "unverified",
    verification_current: m.verification_status === "verified",
    verified_domain: m.verified_domain,
    verified_at: m.verified_at,
  };
}

export function useOwnProfile() {
  return useQuery({
    queryKey: qk.profile.me,
    queryFn: () => unwrap(api.GET("/api/v1/profiles/me")),
  });
}

export function OwnProfileView() {
  const { data: me } = useMe();
  const profile = useOwnProfile();
  if (profile.isLoading) {
    return (
      <Container className="py-8">
        <CardListSkeleton count={3} />
      </Container>
    );
  }
  if (profile.isError || !profile.data) {
    return (
      <Container className="py-8">
        <ErrorState error={profile.error} onRetry={() => void profile.refetch()} />
      </Container>
    );
  }
  const data = profile.data;
  const visibility = VISIBILITY_LABELS[data.preferences.profile_visibility];
  const profileDisplay = {
    ...data,
    courses: data.courses.map(({ course, status }) => ({ id: course.id, code: course.code, title: course.title, status })),
  };
  return (
    <Container className="space-y-6 py-8 sm:py-10">
      <PageHeader
        title="My profile"
        description="What other members see depends on your privacy settings."
        actions={
          <>
            {me?.email_verified ? (
              <Button variant="outline" asChild>
                <Link href={`/students/${data.user_id}`}>
                  <Eye /> View as a member
                </Link>
              </Button>
            ) : null}
            <Button asChild>
              <Link href="/profile/edit">
                <Pencil /> Edit profile
              </Link>
            </Button>
          </>
        }
      />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-6">
          <header className="flex gap-4 rounded-xl bg-card p-5 shadow-xs ring-1 ring-foreground/8 sm:p-6">
            <UserAvatar name={data.display_name} seed={data.user_id} size="xl" />
            <div className="min-w-0 space-y-2">
              <h2 className="text-2xl font-semibold tracking-tight">
                {data.display_name}
                {data.pronouns ? <span className="ml-2 text-base font-normal text-muted-foreground">({data.pronouns})</span> : null}
              </h2>
              {data.headline ? <p className="text-muted-foreground">{data.headline}</p> : null}
              {data.memberships.length > 0 ? (
                <ul className="space-y-2">
                  {[...data.memberships].sort((a, b) => Number(membershipBadge(b).verified) - Number(membershipBadge(a).verified)).map((m) => (
                    <li key={m.id} className="flex flex-wrap items-center gap-2 text-sm">
                      <span>
                        {label(RELATIONSHIP_LABELS, m.relationship)} · {m.university.short_name || m.university.name}
                        {m.major ? ` · ${m.major.name}` : ""}
                      </span>
                      <VerificationBadge affiliation={membershipBadge(m)} />
                      {m.is_public ? null : (
                        <Badge variant="muted">
                          <EyeOff aria-hidden="true" /> Hidden
                        </Badge>
                      )}
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          </header>
          <ProfileSections
            profile={profileDisplay}
            emptyHint={
              <>
                Your profile is empty. <Link href="/profile/edit" className="font-medium text-primary-ink hover:underline">Add a bio, interests and courses</Link> so the right people can find you.
              </>
            }
            main={me?.email_verified ? <ContributionsCard userId={me.id} name={data.display_name} own /> : null}
            part="main"
          />
        </div>
        <aside className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>Profile completion</CardTitle>
              <CardDescription>{data.completion.percent}% complete</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <Progress value={data.completion.percent} aria-label="Profile completion" />
              {data.completion.missing.length > 0 ? (
                <ul className="space-y-2.5 text-sm">
                  {data.completion.missing.map((item) => (
                    <li key={item.key}>
                      <span className="font-medium">{item.label}</span>
                      <span className="block text-muted-foreground">{item.hint}</span>
                    </li>
                  ))}
                </ul>
              ) : null}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Privacy</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              <p>
                <span className="text-muted-foreground">Who can view: </span>
                {visibility?.label ?? data.preferences.profile_visibility}
              </p>
              <p>
                <span className="text-muted-foreground">In search: </span>
                {data.preferences.discoverable ? "Yes" : "No, hidden"}
              </p>
              <p>
                <span className="text-muted-foreground">Connection requests: </span>
                {data.preferences.accepts_connection_requests ? "Accepting" : "Paused"}
              </p>
              <Button variant="outline" size="sm" asChild className="mt-2">
                <Link href="/settings/privacy">Privacy settings</Link>
              </Button>
            </CardContent>
          </Card>
          {/* Short facts (Open to, Courses, Interests, Skills, Clubs) sit with the other side panels. */}
          <ProfileSections profile={profileDisplay} part="sidebar" />
        </aside>
      </div>
    </Container>
  );
}

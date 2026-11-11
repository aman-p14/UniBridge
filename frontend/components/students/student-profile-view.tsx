"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bookmark, BookmarkCheck, Eye, UserX } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { ConnectionActions, RemoveConnectionDialog } from "@/components/connections/connection-actions";
import { Container } from "@/components/layout/container";
import { ProfileSections } from "@/components/profile/profile-sections";
import { MessageButton } from "@/components/messages/message-button";
import { ContributionsCard } from "@/components/questions/contributions";
import { MemberSafetyMenu } from "@/components/safety/member-safety-menu";
import { DemoBadge, VerificationBadge } from "@/components/shared/badges";
import { CardListSkeleton, EmptyState } from "@/components/shared/states";
import { UserAvatar } from "@/components/shared/user-avatar";
import { MemberAccessError } from "@/components/students/member-access-gate";
import { affiliationLine } from "@/components/students/student-card";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useMe } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type { PublicProfile } from "@/lib/api/types";
import { toastError } from "@/lib/forms";

function SaveProfileButton({ profile }: { profile: PublicProfile }) {
  const queryClient = useQueryClient();
  const key = qk.profile.detail(profile.id);
  const saved = profile.viewer_context.is_saved ?? false;
  const toggle = useMutation({
    mutationFn: (next: boolean) => {
      const options = { params: { path: { user_id: profile.id } } };
      return next
        ? unwrap(api.POST("/api/v1/profiles/{user_id}/save", options))
        : unwrap(api.DELETE("/api/v1/profiles/{user_id}/save", options));
    },
    onMutate: async (next) => {
      await queryClient.cancelQueries({ queryKey: key });
      const previous = queryClient.getQueryData<PublicProfile>(key);
      queryClient.setQueryData<PublicProfile>(key, (old) =>
        old ? { ...old, viewer_context: { ...old.viewer_context, is_saved: next } } : old,
      );
      return { previous };
    },
    onError: (error, _next, context) => {
      queryClient.setQueryData(key, context?.previous);
      toastError(error, "We couldn't update your saved profiles.");
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: key });
      void queryClient.invalidateQueries({ queryKey: qk.saved.profiles });
    },
  });
  return (
    // Icon-only on phones (the name stays for screen readers), so the header's actions fit one row.
    <Button
      variant={saved ? "secondary" : "outline"}
      aria-pressed={saved}
      disabled={toggle.isPending}
      onClick={() => toggle.mutate(!saved)}
      className="max-sm:w-11 max-sm:px-0"
    >
      {toggle.isPending ? <Spinner /> : saved ? <BookmarkCheck /> : <Bookmark />}
      <span className="max-sm:sr-only">{saved ? "Saved" : "Save profile"}</span>
    </Button>
  );
}

export function StudentProfileView({ userId }: { userId: string }) {
  const { data: me } = useMe();
  const [removing, setRemoving] = useState(false);
  const profile = useQuery({
    queryKey: qk.profile.detail(userId),
    queryFn: () => unwrap(api.GET("/api/v1/profiles/{user_id}", { params: { path: { user_id: userId } } })),
  });

  const back = (
    <Button variant="ghost" size="sm" asChild className="-ml-2">
      <Link href="/students">
        <ArrowLeft /> Students
      </Link>
    </Button>
  );

  if (profile.isLoading) {
    return (
      <Container className="space-y-6 py-8">
        {back}
        <CardListSkeleton count={2} />
      </Container>
    );
  }
  if (profile.isError || !profile.data) {
    // 404 covers "doesn't exist" and "not visible to you" alike (no hidden-profile oracle).
    const notFound = isApiError(profile.error) && (profile.error.status === 404 || profile.error.status === 422);
    return (
      <Container className="space-y-6 py-8">
        {back}
        {notFound ? (
          <EmptyState
            icon={UserX}
            title="This profile isn't available"
            description="It may not exist, or the member has chosen who can see it."
            action={
              <Button variant="outline" asChild>
                <Link href="/students">Find other students</Link>
              </Button>
            }
          />
        ) : (
          <MemberAccessError error={profile.error} onRetry={() => void profile.refetch()} />
        )}
      </Container>
    );
  }

  const data = profile.data;
  const isSelf = me?.id === data.id;
  const context = data.viewer_context;
  const connectionId = context.connection_status === "connected" ? (context.connection_id ?? null) : null;
  // Verified first, so the strongest evidence leads; otherwise the member's own order.
  const affiliations = [...data.affiliations].sort((a, b) => Number(b.verified) - Number(a.verified));
  return (
    <Container className="space-y-6 py-8">
      {back}
      {isSelf ? (
        <Alert>
          <Eye aria-hidden="true" />
          <AlertDescription>
            This is how other members see your profile. <Link href="/profile/edit">Edit your profile</Link>.
          </AlertDescription>
        </Alert>
      ) : null}
      <header className="flex flex-col gap-5 rounded-xl bg-card p-5 shadow-xs ring-1 ring-foreground/8 sm:flex-row sm:items-start sm:justify-between sm:p-6">
        <div className="flex min-w-0 gap-4">
          <UserAvatar name={data.display_name} seed={data.id} size="xl" />
          <div className="min-w-0 space-y-2">
            <h1 className="flex flex-wrap items-center gap-2 text-2xl font-semibold tracking-tight">
              {data.display_name}
              {data.pronouns ? <span className="text-base font-normal text-muted-foreground">({data.pronouns})</span> : null}
              {data.is_demo ? <DemoBadge /> : null}
            </h1>
            {data.headline ? <p className="text-muted-foreground">{data.headline}</p> : null}
            {affiliations.length > 0 ? (
              <ul className="space-y-2">
                {affiliations.map((affiliation) => (
                  <li key={affiliation.university_id} className="flex flex-wrap items-center gap-2 text-sm">
                    <Link href={`/universities/${affiliation.university_slug}`} className="hover:text-primary-ink hover:underline">
                      {affiliationLine(affiliation)}
                    </Link>
                    <VerificationBadge affiliation={affiliation} />
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        </div>
        {!isSelf ? (
          // One primary action (Message when connected, otherwise Connect or Review request);
          // Save is secondary, and removing a connection lives in the "…" menu.
          <div className="flex flex-wrap items-center gap-2 max-sm:[&_[data-slot=button]]:h-11 sm:justify-end">
            <ConnectionActions
              userId={data.id}
              name={data.display_name}
              state={context}
              universityId={data.affiliations[0]?.university_id}
              removeInMenu
            />
            {context.can_message ? (
              <MessageButton userId={data.id} name={data.display_name} conversationId={context.conversation_id} variant="default" />
            ) : null}
            <SaveProfileButton profile={data} />
            <MemberSafetyMenu
              userId={data.id}
              name={data.display_name}
              onRemoveConnection={connectionId ? () => setRemoving(true) : undefined}
            />
          </div>
        ) : null}
      </header>
      {!isSelf && connectionId ? (
        <RemoveConnectionDialog
          userId={data.id}
          name={data.display_name}
          connectionId={connectionId}
          open={removing}
          onOpenChange={setRemoving}
        />
      ) : null}
      <ProfileSections
        profile={{ ...data, courses: data.courses ?? null }}
        emptyHint={`${data.display_name} hasn't added more details yet.`}
        main={<ContributionsCard userId={data.id} name={data.display_name} own={isSelf} />}
      />
    </Container>
  );
}

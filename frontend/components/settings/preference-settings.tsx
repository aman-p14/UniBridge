"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { ErrorState, LineSkeleton } from "@/components/shared/states";
import { SwitchRow } from "@/components/shared/switch-row";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { PreferencesOut, PreferencesUpdate, ProfileVisibility } from "@/lib/api/types";
import { toastError } from "@/lib/forms";
import { COURSE_VISIBILITY_LABELS, VISIBILITY_LABELS } from "@/lib/labels";

function usePreferences() {
  return useQuery({
    queryKey: qk.preferences,
    queryFn: () => unwrap(api.GET("/api/v1/preferences")),
  });
}

/** Each change saves immediately (optimistic, rolled back on error). */
function useUpdatePreferences() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (changes: PreferencesUpdate) => unwrap(api.PATCH("/api/v1/preferences", { body: changes })),
    onMutate: async (changes) => {
      await queryClient.cancelQueries({ queryKey: qk.preferences });
      const previous = queryClient.getQueryData<PreferencesOut>(qk.preferences);
      queryClient.setQueryData<PreferencesOut>(qk.preferences, (old) => (old ? ({ ...old, ...changes } as PreferencesOut) : old));
      return { previous };
    },
    onError: (error, _changes, context) => {
      queryClient.setQueryData(qk.preferences, context?.previous);
      toastError(error, "We couldn't save that setting.");
    },
    onSuccess: (saved) => queryClient.setQueryData(qk.preferences, saved),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: qk.profile.me });
      void queryClient.invalidateQueries({ queryKey: qk.students.all });
    },
  });
}

function VisibilityChoice({
  id,
  value,
  onChange,
  labels = VISIBILITY_LABELS,
}: {
  id: string;
  value: ProfileVisibility;
  onChange: (value: ProfileVisibility) => void;
  labels?: typeof VISIBILITY_LABELS;
}) {
  return (
    <RadioGroup value={value} onValueChange={(next) => onChange(next as ProfileVisibility)}>
      {Object.entries(labels).map(([option, text]) => (
        <Field key={option} orientation="horizontal" className="items-start rounded-lg border bg-card p-3">
          <RadioGroupItem id={`${id}-${option}`} value={option} className="mt-0.5" />
          <div>
            <FieldLabel htmlFor={`${id}-${option}`}>{text.label}</FieldLabel>
            <FieldDescription>{text.description}</FieldDescription>
          </div>
        </Field>
      ))}
    </RadioGroup>
  );
}

function PreferencesGate({ children }: { children: (prefs: PreferencesOut) => ReactNode }) {
  const preferences = usePreferences();
  if (preferences.isLoading) return <LineSkeleton lines={6} />;
  if (preferences.isError || !preferences.data) {
    return <ErrorState error={preferences.error} onRetry={() => void preferences.refetch()} />;
  }
  return <>{children(preferences.data)}</>;
}

export function PrivacySettings() {
  const update = useUpdatePreferences();
  return (
    <PreferencesGate>
      {(prefs) => (
        <>
          <Card>
            <CardHeader>
              <CardTitle>Discovery</CardTitle>
              <CardDescription>Hidden fields never influence search, filters or recommendations.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <SwitchRow
                id="pref-discoverable"
                label="Show me in student search and recommendations"
                description="When off, members can only reach a profile they already have a link to (and only if your visibility allows it)."
                checked={prefs.discoverable}
                onCheckedChange={(discoverable) => update.mutate({ discoverable })}
              />
              <SwitchRow
                id="pref-requests"
                label="Accept connection requests"
                description="Turn off to pause new requests."
                checked={prefs.accepts_connection_requests}
                onCheckedChange={(accepts_connection_requests) => update.mutate({ accepts_connection_requests })}
              />
              <SwitchRow
                id="pref-prospective"
                label="Accept questions from prospective students"
                checked={prefs.accepts_prospective_questions}
                onCheckedChange={(accepts_prospective_questions) => update.mutate({ accepts_prospective_questions })}
              />
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Who can view my profile</CardTitle>
              <CardDescription>Members always need a confirmed email to view profiles.</CardDescription>
            </CardHeader>
            <CardContent>
              <VisibilityChoice
                id="pref-profile-visibility"
                value={prefs.profile_visibility}
                onChange={(profile_visibility) => update.mutate({ profile_visibility })}
              />
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Who can see my courses</CardTitle>
              <CardDescription>Terms are never shown. Course matches only use courses the viewer is allowed to see.</CardDescription>
            </CardHeader>
            <CardContent>
              <VisibilityChoice
                id="pref-course-visibility"
                labels={COURSE_VISIBILITY_LABELS}
                value={prefs.course_visibility}
                onChange={(course_visibility) => update.mutate({ course_visibility })}
              />
            </CardContent>
          </Card>
        </>
      )}
    </PreferencesGate>
  );
}

export function NotificationSettings() {
  const update = useUpdatePreferences();
  return (
    <PreferencesGate>
      {(prefs) => (
        <Card>
          <CardHeader>
            <CardTitle>Email notifications</CardTitle>
            <CardDescription>
              Security and account emails (verification, password resets, sign-in alerts) are always sent.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <SwitchRow
              id="pref-email-requests"
              label="Connection requests"
              checked={prefs.email_connection_requests}
              onCheckedChange={(email_connection_requests) => update.mutate({ email_connection_requests })}
            />
            <SwitchRow
              id="pref-email-accepted"
              label="Accepted requests"
              checked={prefs.email_connection_accepted}
              onCheckedChange={(email_connection_accepted) => update.mutate({ email_connection_accepted })}
            />
            <SwitchRow
              id="pref-email-messages"
              label="New messages"
              description="At most one email per conversation every 6 hours."
              checked={prefs.email_messages}
              onCheckedChange={(email_messages) => update.mutate({ email_messages })}
            />
            <SwitchRow
              id="pref-email-answers"
              label="Answers to my questions"
              checked={prefs.email_answers}
              onCheckedChange={(email_answers) => update.mutate({ email_answers })}
            />
          </CardContent>
        </Card>
      )}
    </PreferencesGate>
  );
}
